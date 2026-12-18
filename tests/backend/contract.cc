#include "bridge/bridge.hh"
#include <cassert>
#include <cstring>

class Fixture final : public cpu_bridge::Bridge {
    uint64_t cycle = 0, wake = 0, token = 0;
    uint64_t cycleNow() const override {
        return cycle;
    }
    void scheduleIssue(uint64_t delay, uint64_t id) override {
        assert(!delay && id == 1);
    }
    void scheduleDrive(uint64_t delay, uint64_t generation) override {
        wake = cycle + delay;
        token = generation;
    }
    void accessMemory(uint64_t, uint8_t *data, uint32_t size, bool write) override {
        if (!write)
            std::memset(data, 0, size);
    }

  public:
    void test() {
        limit = 1;
        start({"", "", ""});
        arm();
        assert(wake == 7 && retries == 1);
        const auto stale = token;
        cycle = 1;
        auto &pending = flight.at(1);
        assert(pending.data[1] == 91);
        lines.clear();
        receive(&pending);
        assert(wake == 1);
        CpuStep result{};
        assert(!advance(stale, result));
        cycle = wake;
        assert(advance(token, result) && result.tick == 1);
        assert(responseRetries == 1 && responsesEmpty() && flight.empty());
    }
};

int main() {
    Fixture{}.test();
}
