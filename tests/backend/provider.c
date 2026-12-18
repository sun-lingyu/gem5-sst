/* Test-only C11 implementation. No simulator libraries or headers. */
#include "bridge/backend.h"
#include <assert.h>
#include <string.h>

struct CpuBackend {
    CpuHost host;
    unsigned attempts, retries, merges;
    uint64_t next;
};
static CpuBackend cpu;

static void destroy(CpuBackend *b) {
    assert(b == &cpu);
}

static CpuError start(CpuBackend *b, const CpuConfig *config) {
    (void)config;
    CpuHost h = b->host;
    uint8_t payload[64] = {1, 2, 3};
    CpuRequest r = {1, 64, 0, 0, 64, CPU_WRITE, CPU_NEEDS_RESPONSE, payload};
    uint32_t accepted = 0;
    assert(!h.request(h.context, &r, &accepted) && accepted);
    memset(payload, 0, sizeof payload);
    assert(!h.functional(h.context, NULL, 64, payload, 3, 0));
    assert(payload[0] == 1 && payload[1] == 2 && payload[2] == 3);
    payload[0] = 91;
    assert(!h.functional(h.context, NULL, 65, payload, 1, 1));
    r.id = 2;
    assert(!h.request(h.context, &r, &accepted) && !accepted);
    return NULL;
}

static CpuError next_tick(CpuBackend *b, uint64_t *tick) {
    *tick = b->next;
    return NULL;
}

static CpuError complete(CpuBackend *b, const CpuCompletion *r) {
    assert(r->id == 1 && r->tick == 1 && !r->draining);
    b->next = r->tick;
    return NULL;
}

static CpuError send_response(CpuBackend *b, uint64_t id, uint32_t *accepted) {
    assert(id == 1);
    *accepted = b->attempts++ != 0;
    return NULL;
}

static CpuError retry(CpuBackend *b) {
    ++b->retries;
    return NULL;
}

static CpuError merge(CpuBackend *b, void *operation, uint64_t id) {
    (void)operation;
    assert(id == 1);
    ++b->merges;
    return NULL;
}

static CpuError run_until(CpuBackend *b, uint64_t deadline, CpuStep *step) {
    CpuHost h = b->host;
    assert(deadline == 1 && b->merges == 1);
    assert(!h.flush(h.context, 0));
    assert(!h.flush(h.context, 0));
    assert(b->attempts == 1 && !b->retries);
    assert(!h.flush(h.context, 1));
    assert(b->attempts == 2 && b->retries == 1);
    *step = (CpuStep){deadline, 0, 1};
    return NULL;
}

CpuError cpu_backend_open(uint32_t version, const CpuHost *host, CpuApi *api) {
    assert(version == CPU_BACKEND_ABI);
    cpu.host = *host;
    cpu.next = 7;
    *api =
        (CpuApi){&cpu, destroy, start, next_tick, run_until, complete, send_response, retry, merge};
    return NULL;
}
