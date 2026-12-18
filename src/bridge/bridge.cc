#include "bridge/bridge.hh"
#include "bridge/error.hh"
#include <algorithm>

namespace cpu_bridge {
Bridge::~Bridge() {
    if (api.destroy)
        api.destroy(api.instance);
}

void Bridge::start(const CpuConfig &config) {
    const CpuHost host{
        this,
        [](void *ctx, const CpuRequest *r, uint32_t *accepted) {
            return protect([&] { *accepted = static_cast<Bridge *>(ctx)->request(*r); });
        },
        [](void *ctx, void *op, uint64_t addr, uint8_t *data, uint32_t size, uint32_t write) {
            return protect(
                [&] { static_cast<Bridge *>(ctx)->functional(op, addr, data, size, write); });
        },
        [](void *ctx, uint32_t retry) {
            return protect([&] { static_cast<Bridge *>(ctx)->flush(retry); });
        }};
    check(cpu_backend_open(CPU_BACKEND_ABI, &host, &api));
    if (!api.instance || !api.start || !api.destroy || !api.next_tick || !api.run_until ||
        !api.complete || !api.send_response || !api.retry_request || !api.merge_functional)
        throw std::runtime_error("Incomplete CPU backend API");
    check(api.start(api.instance, &config));
}

// Only the earliest live wakeup advances the CPU. Anchor it to an absolute tick.
void Bridge::arm() {
    uint64_t target;
    check(api.next_tick(api.instance, &target));
    if (target >= armed)
        return;
    const auto cycle = cycleNow();
    if (target < cycle)
        throw std::runtime_error("Unscheduled past CPU event");
    armed = target;
    scheduleDrive(target - cycle, ++generation);
}

bool Bridge::advance(uint64_t token, CpuStep &step) {
    if (ended || token != generation)
        return false;
    const auto deadline = cycleNow();
    if (deadline != armed)
        throw std::runtime_error("Unexpected CPU wakeup time");
    armed = UINT64_MAX;
    check(api.run_until(api.instance, deadline, &step));
    if (step.tick > deadline || (!step.exited && step.tick != deadline))
        throw std::runtime_error("CPU backend missed the requested deadline");
    ended = step.exited;
    if (!ended)
        arm();
    return ended;
}

bool Bridge::request(const CpuRequest &r) {
    if (flight.size() + responses.size() >= limit) {
        needRetry = true;
        ++retries;
        return false;
    }
    const auto now = cycleNow();
    if (now < r.tick)
        throw std::runtime_error("CPU ahead of SST");
    maxSkew = std::max(maxSkew, now - r.tick);
    if (r.command != CPU_READ && r.command != CPU_WRITE && r.command != CPU_NOTICE)
        throw std::runtime_error("Unsupported CPU command");
    auto flag = [&](uint32_t mask) { return (r.flags & mask) != 0; };
    PendingAccess t{r.id,
                    r.address,
                    r.size,
                    r.command == CPU_WRITE,
                    flag(CPU_CACHEABLE),
                    r.command != CPU_NOTICE,
                    flag(CPU_EVICTION),
                    flag(CPU_DIRTY),
                    flag(CPU_CACHED_ABOVE),
                    flag(CPU_NEEDS_RESPONSE),
                    false,
                    {}};
    if (t.write) {
        if (!r.data || !r.size)
            throw std::runtime_error("Write missing its payload");
        t.data.assign(r.data, r.data + r.size);
        ++writeReq;
    } else if (t.access) {
        ++readReq;
    }
    if (t.access) {
        auto &q = lines[t.addr & ~uint64_t(63)];
        if (!q.empty())
            ++conflicts;
        q.push_back(r.id);
    }
    if (!flight.emplace(r.id, std::move(t)).second)
        throw std::runtime_error("Duplicate CPU request");
    ++requests;
    maxOutstanding = std::max<uint64_t>(maxOutstanding, flight.size());
    scheduleIssue(r.delay, r.id);
    return true;
}

void Bridge::receive(PendingAccess *t) {
    const auto now = cycleNow();
    const CpuCompletion result{t->id,
                               now,
                               uint32_t(t->data.size()),
                               t->dirtyResponse,
                               ended,
                               t->data.empty() || t->write ? nullptr : t->data.data()};
    check(api.complete(api.instance, &result));
    if (t->needsResponse)
        responses.push_back(t->id);
    flight.erase(result.id);
    if (!ended)
        arm();
}

void Bridge::flush(bool retry) {
    if (retry) {
        if (!responseBlocked)
            throw std::runtime_error("Unexpected response retry");
        responseBlocked = false;
    }
    // A refused response waits exclusively for the CPU's retry notification.
    if (responseBlocked)
        return;
    while (!responses.empty()) {
        uint32_t accepted = 0;
        check(api.send_response(api.instance, responses.front(), &accepted));
        if (!accepted) {
            ++responseRetries;
            responseBlocked = true;
            return;
        }
        responses.pop_front();
    }
    if (needRetry && flight.size() + responses.size() < limit) {
        needRetry = false;
        check(api.retry_request(api.instance));
    }
}

void Bridge::functional(void *op, uint64_t addr, uint8_t *data, uint32_t size, bool write) {
    accessMemory(addr, data, size, write);
    for (auto id : responses)
        check(api.merge_functional(api.instance, op, id));
    // Ordered IDs overlay newer pending writes last.
    for (auto &[id, t] : flight) {
        if (!t.write)
            continue;
        auto lo = std::max(t.addr, addr), hi = std::min(t.addr + t.size, addr + size);
        for (auto a = lo; a < hi; ++a) {
            if (write)
                t.data[a - t.addr] = data[a - addr];
            else
                data[a - addr] = t.data[a - t.addr];
        }
        if (write)
            check(api.merge_functional(api.instance, op, id));
    }
}
} // namespace cpu_bridge
