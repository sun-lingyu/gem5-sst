#include "bridge/bridge.hh"
#include "sst/private_memory.hh"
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
    slctest::PrivateFunctionalMemory image;
    void accessMemory(uint64_t addr, uint8_t *data, uint32_t size, bool write) override {
        image.access(addr, data, size, write);
    }

  public:
    void test() {
        image.limit = 8192;
        // Zero fill, page split, exact byte stores, isolation and wrap.
        uint8_t buf[4] = {1,2,3,4};
        image.access(4095, buf, 2, true);
        image.access(4094, buf, 4, false);
        assert(!buf[0] && buf[1]==1 && buf[2]==2 && !buf[3]);
        for (uint64_t a : {uint64_t(8191), UINT64_MAX}) {
            try {
                image.access(a, buf, 2, false);
                assert(false);
            } catch (const std::out_of_range&) {}
        }
        limit = 1;
        start({"", "", ""});
        arm();
        assert(wake == 7 && retries == 1);
        const auto stale = token;
        cycle = 1;
        auto &pending = flight.at(1);
        assert(pending.data[1] == 91);
        image.access(pending.addr, pending.data.data(), pending.size, true);
        image.access(64, buf, 3, false);
        assert(buf[0]==1 && buf[1]==91 && buf[2]==3);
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
