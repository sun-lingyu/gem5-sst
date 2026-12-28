#include <sst/core/sst_config.h>
#include <sst/core/component.h>
#include <sst/core/link.h>
#include <sst/core/event.h>
#include <sst/core/interfaces/stringEvent.h>
#include "private_memory.hh"
#include <sst/core/interfaces/stdMem.h>
#include <sst/elements/memHierarchy/exclusive.h>
#include <sst/elements/memHierarchy/datastream/stream.h>
#include <cstdlib>
#include "bridge/bridge.hh"
#include <fstream>
#include <stdexcept>
#include <unordered_set>
#include <utility>

namespace slctest {
// Only self-links carry these events. All traffic leaving the bridge is StandardMem.
struct Wakeup : SST::Event {
    uint64_t id = 0;
    Wakeup() = default;
    explicit Wakeup(uint64_t value) : id(value) {}
    void serialize_order(SST::Core::Serialization::serializer &ser) override {
        SST::Event::serialize_order(ser);
        SST_SER(id);
    }
    ImplementSerializable(slctest::Wakeup);
};

class Gem5 : public SST::Component, private cpu_bridge::Bridge {
    SST::Link *issueLink, *driveLink;
    bool exclusive = true;
    using Mem = SST::Interfaces::StandardMem;
    using Tagged = DataStream::Requests<Mem>;
    static constexpr DataStream::RequesterId requester = 1;
    DataStream::Config streams;
    DataStream::RequesterStats localStats;
    DataStream::RequesterStats *ledger = nullptr;
    PrivateFunctionalMemory image;
    ExclusiveCPU::Domain localDomain;
    SST::Link* control = nullptr;
    void releaseUpper(uint64_t line) {
        if (control) control->send(new SST::Interfaces::StringEvent("1 release " + std::to_string(line)));
        else {
            domain->upper.erase(line);
            domain->check(line);
        }
    }
    Mem *memory = nullptr;
    ExclusiveCPU::Domain *domain = nullptr;
    std::unordered_map<uint64_t, uint64_t> ids;
    std::unordered_set<uint64_t> ready, promoted, written;
    uint64_t sharedDirty = 0, sharedSpills = 0, sharedPromoted = 0, sharedRereads = 0;
    uint64_t sent = 0, completed = 0, notices = 0, dirtyReceived = 0;
    uint64_t cleanDrops = 0, cleanIssued = 0, dirtyIssued = 0;
    std::string script, program, outdir;

    uint64_t cycleNow() const override {
        return getCurrentSimCycle();
    }
    void scheduleIssue(uint64_t delay, uint64_t id) override {
        issueLink->send(delay, new Wakeup(id));
    }
    void scheduleDrive(uint64_t delay, uint64_t token) override {
        driveLink->send(delay, new Wakeup(token));
    }
    void accessMemory(uint64_t address, uint8_t *data, uint32_t size, bool write) override {
        if (control) image.access(address, data, size, write);
        else domain->functional(address, data, size, write);
    }

    void observe(uint64_t addr, ExclusiveCPU::Action kind) {
        if (addr < 0x10010000 || addr >= 0x10050000)
            return;
        using A = ExclusiveCPU::Action;
        if (kind == A::DirtyPromotion) {
            ++sharedDirty;
            promoted.insert(addr);
        }
        if (kind == A::Writeback) {
            ++sharedSpills;
            if (promoted.count(addr)) {
                ++sharedPromoted;
                written.insert(addr);
            }
        }
        if (kind == A::Miss && written.count(addr))
            ++sharedRereads;
    }

    uint16_t streamFor(uint64_t addr, bool cacheable) {
        if (!cacheable) return 0;
        return streams.regions[requester].match(addr, streams.mapped("cpu_default"));
    }

    void issue(uint64_t line) {
        auto id = lines.at(line).front();
        if (!ready.erase(id))
            return;
        auto *t = &flight.at(id);
        using namespace ExclusiveCPU;
        const DataStream::StreamTag tag{requester, streamFor(line, t->cacheable)};
        const bool skip = tag.stream == 0;
        if (control) image.validate(t->addr, t->size);
        auto& counts = (*ledger)[tag];
        counts.issue(t->size, skip);
        if (exclusive && t->write && t->eviction && !t->cachedAbove && skip) {
            releaseUpper(line);
            if (!t->dirty) {
                ++counts.drops;
                ++counts.completed;
                ++cleanDrops;
                ++notices;
                retire(line, id, t);
                return;
            }
        }
        Mem::Request *req = nullptr;
        if (t->write) {
            // Non-posted even for one-way gem5 evictions. A bridge credit
            // remains occupied until the cache acknowledges the victim.
            if (exclusive && t->eviction && !skip && !t->cachedAbove) {
                if (t->dirty)
                    ++dirtyIssued;
                else
                    ++cleanIssued;
            }
            uint32_t flags = (exclusive ? Cpu : 0) | (t->eviction ? Eviction : 0) | (t->dirty ? Dirty : 0) |
                             (t->cachedAbove ? CachedAbove : 0);
            req = new Tagged::Write(tag, t->addr, t->size, t->data, false, flags);
        } else
            req = new Tagged::Read(tag, t->addr, t->size, exclusive ? Cpu : 0);
        if (skip)
            req->setNoncacheable();
        if (!ids.emplace(req->getID(), id).second)
            throw std::runtime_error("Duplicate request");
        ++sent;
        memory->send(req);
    }

    void dispatch(SST::Event *event) {
        auto *t = &flight.at(static_cast<Wakeup *>(event)->id);
        delete event;
        if (!t->access) {
            // CleanEvict and Upgrade carry no payload or transfer of ownership.
            if (exclusive && t->eviction && !t->cachedAbove) {
                ++cleanDrops;
                auto addr = t->addr & ~uint64_t(63);
                releaseUpper(addr);
            }
            ++notices;
            receive(t);
            return;
        }
        ready.insert(t->id);
        issue(t->addr & ~uint64_t(63));
    }

    void returned(Mem::Request *response) {
        auto id = ids.at(response->getID());
        ids.erase(response->getID());
        auto *t = &flight.at(id);
        if (response->getFail())
            throw std::runtime_error("StandardMem request failed");
        if (!t->write) {
            auto *read = dynamic_cast<Mem::ReadResp *>(response);
            if (!read || read->data.size() != t->size)
                throw std::runtime_error("Bad read response");
            if (control) {
                t->data.resize(t->size);
                image.access(t->addr, t->data.data(), t->size, false);
            } else t->data = std::move(read->data);
            t->dirtyResponse = read->getFlag(ExclusiveCPU::DirtyResponse);
            if (t->dirtyResponse)
                ++dirtyReceived;
        } else if (!dynamic_cast<Mem::WriteResp *>(response))
            throw std::runtime_error("Missing write ack");
        // Commit the latest bridge copy, never an old event payload.
        // Same-line requests cannot issue until this one retires.
        if (control && t->write && (!t->eviction || t->dirty))
            image.access(t->addr, t->data.data(), t->size, true);
        auto& tag = dynamic_cast<DataStream::Metadata&>(*response).tag;
        if (tag.requester != requester || tag.stream != streamFor(t->addr, t->cacheable))
            throw std::logic_error("Wrong stream on CPU completion");
        ++(*ledger)[tag].completed;
        delete response;
        ++completed;
        retire(t->addr & ~uint64_t(63), id, t);
    }

    void retire(uint64_t line, uint64_t id, cpu_bridge::PendingAccess *t) {
        auto &queue = lines.at(line);
        if (queue.front() != id)
            throw std::runtime_error("Out of order response");
        queue.pop_front();
        receive(t);
        if (queue.empty())
            lines.erase(line);
        else
            issue(line);
    }

    void drive(SST::Event *e) {
        auto token = static_cast<Wakeup *>(e)->id;
        delete e;
        CpuStep step{};
        if (!advance(token, step))
            return;
        std::ofstream f(outdir + "/bridge.json");
        f << "{\"requests\":" << requests << ",\"retries\":" << retries
          << ",\"read_requests\":" << readReq << ",\"write_requests\":" << writeReq
          << ",\"max_request_time_skew_ps\":" << maxSkew
          << ",\"max_outstanding\":" << maxOutstanding << ",\"exit_tick\":" << step.tick
          << ",\"exit_code\":" << step.exit_code << "}\n";
        drain(nullptr);
    }

    SST::Link *drainLink = nullptr;
    void drain(SST::Event *e) {
        delete e;
        if (!flight.empty() || !domain->writebacks.empty()) {
            drainLink->send(1000, new SST::Event);
            return;
        }
        auto &d = *domain;
        if (requests != completed + notices || completed != sent ||
            (!control && (cleanIssued != d.clean + d.refusedClean ||
             dirtyIssued != d.dirty + d.refusedDirty || dirtyReceived != d.dirtyPromotions)) || !lines.empty() ||
            !d.admissions.empty() || !responsesEmpty())
            throw std::runtime_error("Unbalanced StandardMem path at exit");
        std::ostringstream f;
        f << R"({"backend":"memHierarchy.Cache","policy":")" << (exclusive ? "exclusive" : "nine")
          << R"(","reads":)" << readReq << R"(,"writes":)" << writeReq << R"(,"response_retries":)"
          << responseRetries << R"(,"standardmem_sent":)" << sent << R"(,"standardmem_completed":)"
          << completed << R"(,"control_notices":)" << notices << R"(,"same_line_waits":)"
          << conflicts << R"(,"pending":)" << flight.size();
        if (control) {
            f << ",\"upper_copy_bypasses\":" << d.bypass << ",\"nacks\":" << d.nacks
              << ",\"clean_drops\":" << cleanDrops << ",\"dirty_responses\":" << dirtyReceived;
            std::ostringstream done;
            done << "1 done " << cleanIssued << ' ' << dirtyIssued << ' ' << dirtyReceived
                 << ' ' << f.str() << localStats.encode(requester);
            control->send(new SST::Interfaces::StringEvent(done.str()));
            primaryComponentOKToEndSim();
            return;
        }
        if (exclusive) {
            f << R"(,"hits":)" << d.promotions << R"(,"misses":)" << d.misses << R"(,"promotions":)"
              << d.promotions << R"(,"dirty_promotions":)" << d.dirtyPromotions
              << R"(,"read_bypasses":)" << d.misses << R"(,"upper_copy_bypasses":)" << d.bypass
              << R"(,"clean_admissions":)" << d.clean << R"(,"dirty_admissions":)" << d.dirty
              << R"(,"evictions":)" << d.victims << R"(,"dirty_writebacks":)" << d.spills
              << R"(,"clean_drops":)" << cleanDrops << R"(,"invariant_checks":)" << d.checks
              << R"(,"shared_dirty_promotions":)" << sharedDirty << R"(,"shared_dirty_writebacks":)"
              << sharedSpills << R"(,"shared_promoted_writebacks":)" << sharedPromoted
              << R"(,"shared_ram_rereads":)" << sharedRereads << R"(,"dirty_responses":)"
              << dirtyReceived << R"(,"nacks":)" << d.nacks << R"(,"writeback_retries":)"
              << d.races;
        }
        std::ofstream(outdir + "/slc.json") << f.str() << "}";
        primaryComponentOKToEndSim();
    }

  public:
    SST_ELI_REGISTER_COMPONENT(Gem5, "slctest", "Gem5", SST_ELI_ELEMENT_VERSION(1, 0, 0),
                               "CPU backend to StandardMem adapter", COMPONENT_CATEGORY_PROCESSOR)
    SST_ELI_DOCUMENT_SUBCOMPONENT_SLOTS({"memory", "CPU memory interface",
                                         "SST::Interfaces::StandardMem"})
    SST_ELI_DOCUMENT_PORTS({"accounting","Private memory completion",{}})
    SST_ELI_DOCUMENT_PARAMS(
        {"private_bytes","Local CPU address window","0"},{"exclusive", "Use victim ownership transfers", "true"},
                            {"script", "Config", ""}, {"program", "SE binary", ""},
                            {"outdir", "Output", "m5out"}, {"depth", "Outstanding requests", "8"})
    Gem5(SST::ComponentId_t id, SST::Params &p) : Component(id) {
        script = p.find<std::string>("script", "");
        program = p.find<std::string>("program", "");
        outdir = p.find<std::string>("outdir", "m5out");
        limit = p.find<uint64_t>("depth", 8);
        if (!limit)
            throw std::runtime_error("Bridge depth must be positive");
        exclusive = p.find<bool>("exclusive", true);
        memory = loadUserSubComponent<Mem>("memory", SST::ComponentInfo::SHARE_NONE,
                                           getTimeConverter("1ps"),
                                           new Mem::Handler<Gem5, &Gem5::returned>(this));
        auto *cpu = dynamic_cast<ExclusiveCPU::Access *>(memory);
        if (!cpu)
            throw std::runtime_error("Expected extended memHierarchy.standardInterface");
        image.limit = p.find<uint64_t>("private_bytes",0);
        if (image.limit) {
            control = configureLink("accounting");
            if (!control || !exclusive) throw std::invalid_argument("Expected private Exclusive CPU link");
            cpu->usePrivateEndpoint(localDomain);
            ledger = &localStats;
        } else ledger = &dynamic_cast<DataStream::Port&>(*memory).streams();
        domain = &cpu->exclusiveDomain();
        if (const char *text = std::getenv("SLC_STREAM_CONFIG")) {
            streams = DataStream::Config(text);
            std::ofstream(outdir + "/cpu.streams") << text << '\n';
        }
        domain->observe = [this](auto addr, auto kind) { observe(addr, kind); };
        issueLink =
            configureSelfLink("issue", "1ps", new SST::Event::Handler<Gem5, &Gem5::dispatch>(this));
        drainLink =
            configureSelfLink("drain", "1ps", new SST::Event::Handler<Gem5, &Gem5::drain>(this));
        if (getTimeConverter("1ps").getFactor() != 1)
            throw std::runtime_error("The CPU component requires a 1 ps SST timebase");
        driveLink =
            configureSelfLink("drive", "1ps", new SST::Event::Handler<Gem5, &Gem5::drive>(this));
        registerAsPrimaryComponent();
        primaryComponentDoNotEndSim();
    }
    void setup() override {
        if (control) std::ofstream(outdir + "/cpu.place") << getRank().rank << ' ' << getRank().thread << '\n';
        memory->setup();
        arm();
    }
    void finish() override {
        memory->finish();
        if (!control) dynamic_cast<DataStream::Port&>(*memory).streams().save(requester, outdir + "/cpu-streams.csv");
    }
    void init(unsigned phase) override {
        memory->init(phase);
        if (phase)
            return;
        start({script.c_str(), program.c_str(), outdir.c_str()});
    }
};
} // namespace slctest
