// ABI for the reviewed gem5 v25.1.0.1 Linux x86-64 build in run.sh.
// No gem5 includes. Offsets and exported names are specific to this binary.
#pragma once

#include <cstdint>
#include <cstring>
#include <functional>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace binary {
using Bytes = unsigned char;
using Tick = uint64_t;

template <typename T> T read(const void *base, size_t offset) {
    T value;
    std::memcpy(&value, static_cast<const Bytes *>(base) + offset, sizeof value);
    return value;
}

struct Command {
    uint64_t attributes;
    int response;
    std::string name;
    static constexpr uint64_t Read = 1, Write = 2, NeedsResponse = 1 << 8, Eviction = 1 << 9;
};
static_assert(sizeof(void *) == 8 && sizeof(Command) == 48);

extern const Command commands[60] asm("_ZN4gem56MemCmd11commandInfoE");
void logLevel(int) asm("_ZN4gem56Logger8setLevelENS0_8LogLevelE");
void signals() asm("_ZN4gem511initSignalsEv");
bool send(void *, void *) asm("_ZN4gem512ResponsePort14sendTimingRespEPNS_6PacketE");
void retryRequest(void *) asm("_ZN4gem512ResponsePort12sendRetryReqEv");
void setData(void *, const Bytes *) asm("_ZN4gem56Packet7setDataEPKh");
void makeResponse(void *) asm("_ZN4gem56Packet12makeResponseEv");
void markDirty(void *) asm("_ZN4gem56Packet18setCacheRespondingEv");
void release(void *) asm("_ZN4gem56PacketD0Ev");
bool merge(void *, void *) asm("_ZN4gem56Packet20trySatisfyFunctionalEPS0_");
Tick now() asm("_ZN4gem57curTickEv");
void *simulate(Tick) asm("_ZN4gem58simulateEm");
std::string cause(void *) asm("_ZNK4gem522GlobalSimLoopExitEvent8getCauseB5cxx11Ev");
int code(void *) asm("_ZNK4gem522GlobalSimLoopExitEvent7getCodeEv");
void *queue(unsigned) asm("_ZN4gem513getEventQueueEj");
void makeEvent(void *, const std::function<void()> &, const std::string &, bool, signed char)
    asm("_ZN4gem520EventFunctionWrapperC1ERKSt8functionIFvvEERKNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEEEba");
void schedule(void *, void *, Tick, bool) asm("_ZN4gem510EventQueue8scheduleEPNS_5EventEmb");

inline Tick next() {
    auto *event = read<void *>(queue(0), 40);
    return event ? read<Tick>(event, 24) : UINT64_MAX;
}

inline void wake(Tick tick, const std::function<void()> &callback) {
    // EventFunctionWrapper takes ownership through the auto-delete flag.
    auto *event = ::operator new(120);
    makeEvent(event, callback, "sst.response", true, 0);
    schedule(queue(0), event, tick, false);
}

struct Packet {
    void *ptr;
    static constexpr uint32_t HasSharers = 1, Responding = 8, CachedAbove = 0x10000;
    static constexpr uint64_t Uncacheable = 0x400;
    const Command &command() const {
        auto id = read<uint32_t>(ptr, 44);
        if (id >= 60)
            throw std::runtime_error("Unexpected command ID");
        return commands[id];
    }
    Bytes *data() const { return read<Bytes *>(ptr, 72); }
    uint64_t address() const { return read<uint64_t>(ptr, 80); }
    uint32_t size() const { return read<uint32_t>(ptr, 92); }
    uint32_t flags() const { return read<uint32_t>(ptr, 40); }
    bool cacheable() const {
        auto *req = read<void *>(ptr, 56);
        return !(read<uint64_t>(req, 96) & Uncacheable);
    }
    uint64_t delay() const {
        return uint64_t(read<uint32_t>(ptr, 152)) + read<uint32_t>(ptr, 160);
    }
    void clearDelay() const {
        std::memset(static_cast<Bytes *>(ptr) + 152, 0, 4);
        std::memset(static_cast<Bytes *>(ptr) + 160, 0, 4);
    }
};
} // namespace binary
