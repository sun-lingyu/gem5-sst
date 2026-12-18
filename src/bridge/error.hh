#pragma once
#include "bridge/backend.h"
#include <cstdio>
#include <stdexcept>

namespace cpu_bridge {
inline void check(CpuError error) {
    if (error)
        throw std::runtime_error(error);
}

// Translate errors on both sides so exceptions never cross a C entry point.
template <class F> CpuError protect(F function) noexcept {
    try {
        function();
        return nullptr;
    } catch (const std::exception &ex) {
        static thread_local char message[2048];
        std::snprintf(message, sizeof message, "%s", ex.what());
        return message;
    } catch (...) {
        return "Unexpected CPU bridge exception";
    }
}
} // namespace cpu_bridge
