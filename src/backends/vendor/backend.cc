#include "bridge/backend.h"

// Reserve the ABI without loading or guessing the interface of an unknown binary.
extern "C" CpuError cpu_backend_open(uint32_t version, const CpuHost *, CpuApi *) {
    if (version != CPU_BACKEND_ABI)
        return "Unsupported CPU backend ABI";
    return "Vendor backend unavailable: no verified library profile or adapter installed";
}
