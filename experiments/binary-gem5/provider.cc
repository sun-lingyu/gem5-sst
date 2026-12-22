// Experimental provider for a fingerprinted, locally built gem5 shared object.
#include "abi.hh"
#include "bridge/error.hh"
#include <iostream>
#include <unordered_map>

// Keep the embedded interpreter owned by the SST process.
extern "C" int Py_IsInitialized();
extern "C" void Py_Initialize();
extern "C" int PyRun_SimpleStringFlags(const char *, void *);
extern "C" void PySys_SetArgvEx(int, wchar_t **, int);

using binary::Command;
using binary::Packet;
using cpu_bridge::check;
using cpu_bridge::protect;

static void python(const char *code) {
    if (PyRun_SimpleStringFlags(code, nullptr))
        throw std::runtime_error("Embedded gem5 Python failed");
}

static CpuBackend *active = nullptr;

struct CpuBackend final {
    CpuHost host;
    void *port = nullptr;
    uint64_t accesses = 0;
    uint64_t next = 1;
    std::unordered_map<uint64_t, binary::Packet> pending;

    explicit CpuBackend(CpuHost h) : host(h) {}

    void start(const CpuConfig &cfg) {
        if (binary::commands[1].name != "ReadReq" || binary::commands[7].name != "WritebackDirty")
            throw std::runtime_error("Unexpected command table");
        if (active) throw std::runtime_error("One CPU domain per process");
        active = this;
        binary::signals();
        if (!Py_IsInitialized())
            Py_Initialize();
        std::vector<std::wstring> args;
        for (std::string s : std::vector<std::string>{
                 "gem5", std::string("--outdir=") + cfg.outdir, cfg.script, cfg.program})
            args.emplace_back(s.begin(), s.end());
        std::vector<wchar_t *> argv;
        for (auto &s : args)
            argv.push_back(s.data());
        PySys_SetArgvEx(argv.size(), argv.data(), 0);
        python("import importer\nimporter.install()\nimport m5\nm5.main()");
        binary::logLevel(2); // WARN
        if (!port || !accesses) throw std::runtime_error("Missing port callbacks");
        std::cout << "BINARY_BACKEND init_accesses=" << accesses << std::endl;
        python("from m5.objects import Root\nfor obj in Root.getInstance().descendants(): obj.startup()\nm5.stats.reset()");
    }

    bool request(void *ptr) {
        Packet p{ptr};
        const auto &cmd = p.command();
        auto attr = cmd.attributes;
        CpuRequest r{next, p.address(), binary::now(), p.delay(), p.size(), 0, 0, nullptr};
        if (p.cacheable()) r.flags |= CPU_CACHEABLE;
        if (attr & Command::Eviction) r.flags |= CPU_EVICTION;
        if (cmd.name == "WritebackDirty") r.flags |= CPU_DIRTY;
        if (p.flags() & Packet::CachedAbove) r.flags |= CPU_CACHED_ABOVE;
        if (attr & Command::NeedsResponse) r.flags |= CPU_NEEDS_RESPONSE;
        auto operation = attr & (Command::Read | Command::Write);
        if (operation == Command::Read) {
            r.command = CPU_READ;
        } else if (operation == Command::Write) {
            r.command = CPU_WRITE;
            r.data = p.data();
        } else if (cmd.name == "CleanEvict" || cmd.name == "UpgradeReq") {
            r.command = CPU_NOTICE;
        } else {
            throw std::runtime_error("Unsupported command: " + cmd.name);
        }
        uint32_t accepted = 0;
        check(host.request(host.context, &r, &accepted));
        if (!accepted) return false;
        pending.emplace(next++, p);
        p.clearDelay();
        return true;
    }
    void retry() { check(host.flush(host.context, 1)); }
    void functional(void *ptr) {
        ++accesses;
        binary::Packet p{ptr};
        check(host.functional(host.context, ptr, p.address(), p.data(), p.size(),
                              (p.command().attributes & Command::Write) != 0));
    }
    void complete(const CpuCompletion &r) {
        auto p = pending.at(r.id);
        auto attr = p.command().attributes;
        if (attr & Command::NeedsResponse) {
            if ((attr & Command::Read) && r.data) {
                if (p.size() != r.size) throw std::runtime_error("Read size mismatch");
                binary::setData(p.ptr, r.data);
            }
            if (r.dirty) {
                if (p.flags() & (Packet::HasSharers | Packet::Responding))
                    throw std::runtime_error("Incompatible dirty promotion");
                binary::markDirty(p.ptr);
            }
            binary::makeResponse(p.ptr);
        } else {
            pending.erase(r.id);
            binary::release(p.ptr);
        }
        if (r.draining) return;
        if (r.tick < binary::now()) throw std::runtime_error("Late completion");
        binary::wake(r.tick, [this] { check(host.flush(host.context, 0)); });
    }

    void run(uint64_t deadline, CpuStep &step) {
        if (deadline < binary::now()) throw std::runtime_error("Late CPU wakeup");
        auto *exit = binary::simulate(deadline - binary::now());
        step = {binary::now(), 0, 0};
        auto reason = binary::cause(exit);
        if (reason == "simulate() limit reached") return;
        step = {binary::now(), binary::code(exit), 1};
        python("import m5.stats\nm5.stats.dump()");
        std::cout << "GEM5_EXIT " << reason << " code=" << step.exit_code << std::endl;
    }
};

extern "C" CpuError cpu_backend_open(uint32_t version, const CpuHost *host, CpuApi *api) {
    if (version != CPU_BACKEND_ABI || !api || !host || !host->request || !host->functional || !host->flush)
        return "Invalid CPU backend contract";
    return protect([&] {
        *api = CpuApi{
            new CpuBackend(*host),
            [](CpuBackend *b) { active = nullptr; delete b; },
            [](CpuBackend *b, const CpuConfig *cfg) { return protect([&] { b->start(*cfg); }); },
            [](CpuBackend *, uint64_t *tick) { return protect([&] { *tick = binary::next(); }); },
            [](CpuBackend *b, uint64_t t, CpuStep *s) { return protect([&] { b->run(t, *s); }); },
            [](CpuBackend *b, const CpuCompletion *r) { return protect([&] { b->complete(*r); }); },
            [](CpuBackend *b, uint64_t id, uint32_t *ok) {
                return protect([&] {
                    *ok = binary::send(b->port, b->pending.at(id).ptr);
                    if (*ok) b->pending.erase(id);
                });
            },
            [](CpuBackend *b) {
                return protect([&] {
                    binary::retryRequest(b->port);
                });
            },
            [](CpuBackend *b, void *op, uint64_t id) {
                return protect([&] { binary::merge(op, b->pending.at(id).ptr); });
            }};
    });
}

// Bind this experiment's port methods at link/load time. Preserve the
// acceptance result for a blocked request and service functional traffic
// through SST during both initialization and execution.
static CpuBackend &endpoint(void *port) {
    if (!active || (active->port && port != active->port))
        throw std::runtime_error("Unexpected outgoing port");
    active->port = port;
    return *active;
}

bool timing(void *, void *) asm("_ZN4gem521OutgoingRequestBridge19OutgoingRequestPort13recvTimingReqEPNS_6PacketE");
bool timing(void *port, void *packet) { return endpoint(port).request(packet); }

void functional(void *, void *) asm("_ZN4gem521OutgoingRequestBridge19OutgoingRequestPort14recvFunctionalEPNS_6PacketE");
void functional(void *port, void *packet) { endpoint(port).functional(packet); }

void retry(void *) asm("_ZN4gem521OutgoingRequestBridge19OutgoingRequestPort13recvRespRetryEv");
void retry(void *port) { endpoint(port).retry(); }

// This build uses secondary interface pointers for the virtual dispatch.
bool timingInterface(binary::Bytes *, void *) asm("_ZThn72_N4gem521OutgoingRequestBridge19OutgoingRequestPort13recvTimingReqEPNS_6PacketE");
bool timingInterface(binary::Bytes *p, void *packet) { return timing(p - 72, packet); }

void functionalInterface(binary::Bytes *, void *) asm("_ZThn80_N4gem521OutgoingRequestBridge19OutgoingRequestPort14recvFunctionalEPNS_6PacketE");
void functionalInterface(binary::Bytes *p, void *packet) { functional(p - 80, packet); }

void retryInterface(binary::Bytes *) asm("_ZThn72_N4gem521OutgoingRequestBridge19OutgoingRequestPort13recvRespRetryEv");
void retryInterface(binary::Bytes *p) { retry(p - 72); }
