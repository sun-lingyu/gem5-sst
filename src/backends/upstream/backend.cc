#include "bridge/backend.h"
#include "bridge/error.hh"
#include <Python.h>
#include <pybind11/embed.h>
#include "base/logging.hh"
#include "mem/external_slave.hh"
#include "mem/packet.hh"
#include "mem/request.hh"
#include "sim/eventq.hh"
#include "sim/simulate.hh"
#include "sim/sim_events.hh"
#include "sim/init_signals.hh"
#include <iostream>
#include <string>
#include <unordered_map>

namespace py = pybind11;
using cpu_bridge::check;
using cpu_bridge::protect;

namespace {
class Port final : public gem5::ExternalSlave::ExternalPort {
    CpuBackend &cpu;

  public:
    Port(const std::string &name, gem5::ExternalSlave &owner, CpuBackend &cpu)
        : ExternalPort(name, owner), cpu(cpu) {}
    bool recvTimingReq(gem5::PacketPtr) override;
    void recvRespRetry() override;
    void recvFunctional(gem5::PacketPtr) override;
    gem5::Tick recvAtomic(gem5::PacketPtr) override {
        throw std::runtime_error("Use timing mode");
    }
};
} // namespace

struct CpuBackend final : gem5::ExternalSlave::Handler {
    CpuHost host;
    Port *port = nullptr;
    uint64_t next = 1;
    std::unordered_map<uint64_t, gem5::PacketPtr> packets;

    explicit CpuBackend(const CpuHost &callbacks) : host(callbacks) {}

    gem5::ExternalSlave::ExternalPort *getExternalPort(const std::string &name,
                                                       gem5::ExternalSlave &owner,
                                                       const std::string &) override {
        if (port)
            throw std::runtime_error("One port expected");
        return port = new Port(name, owner, *this);
    }

    void start(const CpuConfig &config) {
        gem5::ExternalSlave::registerHandler("sst_slc", this);
        gem5::initSignals();
        if (!Py_IsInitialized())
            py::initialize_interpreter();
        py::list args;
        args.append("gem5");
        args.append(std::string("--outdir=") + config.outdir);
        args.append(config.script);
        args.append(config.program);
        py::module_::import("sys").attr("argv") = args;
        py::module_::import("importer").attr("install")();
        py::module_::import("m5").attr("main")();
        gem5::Logger::setLevel(gem5::Logger::WARN);
        py::exec("import m5\nfrom m5.objects import Root\nfor obj in "
                 "Root.getInstance().descendants(): obj.startup()\nm5.stats.reset()");
    }

    void runUntil(uint64_t deadline, CpuStep &step) {
        if (deadline < gem5::curTick())
            throw std::runtime_error("Driver in past");
        auto *ev = gem5::simulate(deadline - gem5::curTick());
        step = {gem5::curTick(), 0, 0};
        if (ev->getCause() != "simulate() limit reached") {
            py::exec("import m5.stats\nm5.stats.dump()");
            step.exited = 1;
            step.exit_code = ev->getCode();
            std::cout << "GEM5_EXIT " << ev->getCause() << " code=" << ev->getCode() << "\n";
        }
    }

    void complete(const CpuCompletion &result) {
        auto *p = packets.at(result.id);
        if (p->needsResponse()) {
            if (p->isRead() && result.data) {
                if (result.size != p->getSize())
                    throw std::runtime_error("Read size mismatch");
                p->setData(result.data);
            }
            if (result.dirty) {
                if (p->hasSharers() || p->cacheResponding())
                    throw std::runtime_error("Dirty promotion has incompatible ownership");
                p->setCacheResponding();
            }
            p->makeResponse();
        } else {
            packets.erase(result.id);
            delete p;
        }
        if (result.draining)
            return;
        if (result.tick < gem5::curTick())
            throw std::runtime_error("Response in past");
        auto *ev = new gem5::EventFunctionWrapper([this]() { check(host.flush(host.context, 0)); },
                                                  "sst.response", true);
        gem5::getEventQueue(0)->schedule(ev, result.tick);
    }
};

bool Port::recvTimingReq(gem5::PacketPtr p) {
    if (p->isRead() && p->isWrite())
        throw std::runtime_error("Cross-boundary RMW unsupported");
    CpuRequest r{};
    r.id = cpu.next;
    r.address = p->getAddr();
    r.tick = gem5::curTick();
    r.delay = uint64_t(p->headerDelay) + p->payloadDelay;
    r.size = p->getSize();
    if (!p->req->isUncacheable())
        r.flags |= CPU_CACHEABLE;
    if (p->isEviction())
        r.flags |= CPU_EVICTION;
    if (p->cmd == gem5::MemCmd::WritebackDirty)
        r.flags |= CPU_DIRTY;
    if (p->isBlockCached())
        r.flags |= CPU_CACHED_ABOVE;
    if (p->needsResponse())
        r.flags |= CPU_NEEDS_RESPONSE;
    if (p->isRead())
        r.command = CPU_READ;
    else if (p->isWrite()) {
        r.command = CPU_WRITE;
        r.data = p->getConstPtr<uint8_t>();
    } else if (p->cmd == gem5::MemCmd::CleanEvict || p->cmd == gem5::MemCmd::UpgradeReq)
        r.command = CPU_NOTICE;
    else
        throw std::runtime_error("Unsupported command: " + p->cmd.toString());

    uint32_t accepted = 0;
    check(cpu.host.request(cpu.host.context, &r, &accepted));
    if (!accepted)
        return false;
    cpu.packets.emplace(cpu.next++, p);
    p->headerDelay = 0;
    p->payloadDelay = 0;
    return true;
}

void Port::recvRespRetry() {
    check(cpu.host.flush(cpu.host.context, 1));
}

void Port::recvFunctional(gem5::PacketPtr p) {
    check(cpu.host.functional(cpu.host.context, p, p->getAddr(), p->getPtr<uint8_t>(), p->getSize(),
                              p->isWrite()));
}

extern "C" CpuError cpu_backend_open(uint32_t version, const CpuHost *host, CpuApi *api) {
    if (version != CPU_BACKEND_ABI)
        return "Unsupported CPU backend ABI";
    if (!api || !host || !host->request || !host->functional || !host->flush)
        return "Missing CPU backend callbacks";
    return protect([&] {
        *api = CpuApi{
            new CpuBackend(*host),
            [](CpuBackend *b) { delete b; },
            [](CpuBackend *b, const CpuConfig *c) { return protect([&] { b->start(*c); }); },
            [](CpuBackend *, uint64_t *tick) {
                return protect([&] {
                    auto *q = gem5::getEventQueue(0);
                    *tick = q->empty() ? UINT64_MAX : q->nextTick();
                });
            },
            [](CpuBackend *b, uint64_t deadline, CpuStep *step) {
                return protect([&] { b->runUntil(deadline, *step); });
            },
            [](CpuBackend *b, const CpuCompletion *r) { return protect([&] { b->complete(*r); }); },
            [](CpuBackend *b, uint64_t id, uint32_t *accepted) {
                return protect([&] {
                    *accepted = b->port->sendTimingResp(b->packets.at(id));
                    if (*accepted)
                        b->packets.erase(id);
                });
            },
            [](CpuBackend *b) { return protect([&] { b->port->sendRetryReq(); }); },
            [](CpuBackend *b, void *operation, uint64_t id) {
                return protect([&] {
                    static_cast<gem5::PacketPtr>(operation)->trySatisfyFunctional(
                        b->packets.at(id));
                });
            }};
    });
}
