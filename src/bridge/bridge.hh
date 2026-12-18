#pragma once
#include "bridge/backend.h"
#include <deque>
#include <map>
#include <unordered_map>
#include <vector>

namespace cpu_bridge {
struct PendingAccess {
    uint64_t id, addr;
    uint32_t size;
    bool write, cacheable, access, eviction, dirty, cachedAbove, needsResponse;
    bool dirtyResponse = false;
    std::vector<uint8_t> data;
};

// The simulator supplies only clock, link and backing-store operations.
class Bridge {
    CpuApi api{};
    uint64_t armed = UINT64_MAX, generation = 0;
    std::deque<uint64_t> responses;
    bool needRetry = false, responseBlocked = false;

    virtual uint64_t cycleNow() const = 0;
    virtual void scheduleIssue(uint64_t delay, uint64_t id) = 0;
    virtual void scheduleDrive(uint64_t delay, uint64_t generation) = 0;
    virtual void accessMemory(uint64_t address, uint8_t *data, uint32_t size, bool write) = 0;
    bool request(const CpuRequest &request);
    void functional(void *operation, uint64_t address, uint8_t *data, uint32_t size, bool write);
    void flush(bool retry);

  protected:
    Bridge() = default;
    virtual ~Bridge();
    Bridge(const Bridge &) = delete;
    Bridge &operator=(const Bridge &) = delete;

    std::map<uint64_t, PendingAccess> flight;
    std::unordered_map<uint64_t, std::deque<uint64_t>> lines;
    uint64_t limit = 0, requests = 0, retries = 0, readReq = 0, writeReq = 0;
    uint64_t maxSkew = 0, maxOutstanding = 0, responseRetries = 0, conflicts = 0;
    bool ended = false;

    void start(const CpuConfig &config);
    void arm();
    bool advance(uint64_t token, CpuStep &step);
    void receive(PendingAccess *access);
    bool responsesEmpty() const {
        return responses.empty();
    }
};
} // namespace cpu_bridge
