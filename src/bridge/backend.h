#ifndef GEM5_SST_BACKEND_H
#define GEM5_SST_BACKEND_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define CPU_BACKEND_ABI 1u
typedef struct CpuBackend CpuBackend;
/* NULL means success. Copy an error string before making another call. */
typedef const char *CpuError;

typedef struct {
    const char *script;
    const char *program;
    const char *outdir;
} CpuConfig;

enum {
    CPU_READ = 1,
    CPU_WRITE = 2,
    CPU_NOTICE = 3,
    CPU_CACHEABLE = 1u << 0,
    CPU_EVICTION = 1u << 1,
    CPU_DIRTY = 1u << 2,
    CPU_CACHED_ABOVE = 1u << 3,
    CPU_NEEDS_RESPONSE = 1u << 4
};

/* IDs increase in admission order. All time fields are picoseconds. */
typedef struct {
    uint64_t id, address, tick, delay;
    uint32_t size, command, flags;
    const uint8_t *data; /* write payload, borrowed for request() only */
} CpuRequest;

typedef struct {
    uint64_t id, tick;
    uint32_t size, dirty, draining;
    const uint8_t *data; /* read result, borrowed for complete() only */
} CpuCompletion;

typedef struct {
    uint64_t tick;
    int32_t exit_code;
    uint32_t exited;
} CpuStep;

typedef struct {
    void *context;
    CpuError (*request)(void *, const CpuRequest *, uint32_t *accepted);
    CpuError (*functional)(void *, void *operation, uint64_t address, uint8_t *data, uint32_t size,
                           uint32_t write);
    CpuError (*flush)(void *, uint32_t response_retry);
} CpuHost;

typedef struct {
    CpuBackend *instance;
    void (*destroy)(CpuBackend *);
    CpuError (*start)(CpuBackend *, const CpuConfig *);
    CpuError (*next_tick)(CpuBackend *, uint64_t *tick); /* UINT64_MAX if idle */
    CpuError (*run_until)(CpuBackend *, uint64_t deadline, CpuStep *);
    CpuError (*complete)(CpuBackend *, const CpuCompletion *);
    CpuError (*send_response)(CpuBackend *, uint64_t id, uint32_t *accepted);
    CpuError (*retry_request)(CpuBackend *);
    CpuError (*merge_functional)(CpuBackend *, void *operation, uint64_t id);
} CpuApi;

/* Each build links exactly one provider. Check version before reading the tables. */
CpuError cpu_backend_open(uint32_t version, const CpuHost *host, CpuApi *api);

#ifdef __cplusplus
}
#endif
#endif
