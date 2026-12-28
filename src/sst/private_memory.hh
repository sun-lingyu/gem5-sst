#pragma once
#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <stdexcept>
#include <unordered_map>

namespace slctest {
// Sparse local functional image below the gem5 caches. Bridge::functional
// overlays pending writes and responses, including stores racing an ACK.
class PrivateFunctionalMemory {
    static constexpr size_t page = 4096;
    std::unordered_map<uint64_t, std::array<uint8_t,page>> pages;
public:
    uint64_t limit = 0;
    void validate(uint64_t addr, size_t size) const {
        if (!size || addr >= limit || size > limit - addr)
            throw std::out_of_range("Outside CPU private window");
    }
    void access(uint64_t addr, uint8_t* bytes, size_t size, bool write) {
        validate(addr, size);
        while (size) {
            size_t offset = addr % page;
            size_t n = std::min(size, page-offset);
            if (write) std::copy_n(bytes,n,pages[addr/page].data()+offset);
            else {
                auto it = pages.find(addr/page);
                if (it == pages.end()) std::fill_n(bytes,n,0);
                else std::copy_n(it->second.data()+offset,n,bytes);
            }
            addr += n;
            size -= n;
            bytes += n;
        }
    }
};
}
