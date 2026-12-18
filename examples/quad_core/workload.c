#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdatomic.h>
#include <string.h>

#define BASE ((uintptr_t)0x100000000ULL)
#ifndef CORES
#define CORES 4
#endif
#define LINES 4096
#define PRESSURE_LINES 16384
typedef struct {
    _Atomic uint64_t epoch;
    uint64_t errors;
    char pad[48];
} Slot;
typedef struct {
    volatile uint64_t word[8];
} Line;
static Slot *const slots = (Slot *)BASE;
static _Atomic uint64_t *const turn = (_Atomic uint64_t *)(BASE + 4096);
static volatile uint64_t *const payload = (volatile uint64_t *)(BASE + 8192);
static Line *const data = (Line *)(BASE + 65536);
static Line *const pressure = (Line *)(BASE + 1048576);
static unsigned core, epoch;
static uint64_t errors, checks, checksum;

static void barrier(void) {
    atomic_store_explicit(&slots[core].epoch, ++epoch, memory_order_release);
    for (unsigned i = 0; i < CORES; i++)
        while (atomic_load_explicit(&slots[i].epoch, memory_order_acquire) < epoch)
            __asm__ volatile("pause");
}
static uint64_t value(unsigned phase, unsigned line, unsigned word) {
    return ((uint64_t)(phase + 1) << 48) ^ ((uint64_t)line * 131 + word * 17 + 3);
}
static void verify(unsigned phase, unsigned begin, unsigned end) {
    for (unsigned i = begin; i < end; i++)
        for (unsigned w = 0; w < 8; w++) {
            uint64_t actual = data[i].word[w];
            errors += actual != value(phase, i, w);
            checksum += actual;
            ++checks;
        }
}
static void fill(unsigned phase, unsigned begin, unsigned end) {
    for (unsigned i = begin; i < end; i++)
        for (unsigned w = 0; w < 8; w++)
            data[i].word[w] = value(phase, i, w);
}
int main(int argc, char **argv) {
    if (argc < 3 || atoi(argv[2]) != CORES) {

#if CORES == 4
        fprintf(stderr, "multicore workload requires four cores\n");
        return 2;
#else
        fprintf(stderr, "multicore workload requires %u cores\n", (unsigned)CORES);
        return 2;
#endif
    }
    core = (unsigned)atoi(argv[1]);
    if (core >= CORES)
        return 2;
    const char *mode = argc > 3 ? argv[3] : "all";
    unsigned begin = core * (LINES / CORES),
             end = begin + LINES / CORES + (core == CORES - 1 ? LINES % CORES : 0);
    unsigned peer = (core + 1) % CORES, pb = peer * (LINES / CORES),
             pe = pb + LINES / CORES + (peer == CORES - 1 ? LINES % CORES : 0);
    barrier();
    /* All cores write disjoint lines concurrently, then read a peer's
       lines through the SAME cacheable physical mapping. */
    fill(0, begin, end);
    barrier();
    verify(0, pb, pe);
    barrier();

    unsigned handoffs = 0;
    if (strcmp(mode, "concurrent") != 0) {
        /* Release/acquire token transfers one dirty payload cache line
           between every pair of consecutive cores, without cross-boundary RMW. */
        for (unsigned round = 0; round < 32; round++) {
            uint64_t ticket = (uint64_t)round * CORES + core;
            while (atomic_load_explicit(turn, memory_order_acquire) != ticket)
                __asm__ volatile("pause");
            for (unsigned w = 0; w < 8; w++) {
                uint64_t expected = ticket ? value((unsigned)ticket - 1, 0, w) : 0;
                errors += payload[w] != expected;
                ++checks;
                payload[w] = value((unsigned)ticket, 0, w);
            }
            atomic_store_explicit(turn, ticket + 1, memory_order_release);
            ++handoffs;
        }
        barrier();
        for (unsigned w = 0; w < 8; w++) {
            errors += payload[w] != value(32 * CORES - 1, 0, w);
            ++checks;
        }
        barrier();
    }

    unsigned migrations = 0;
    if (strcmp(mode, "all") == 0 || strcmp(mode, "migration") == 0) {
        for (unsigned round = 1; round <= 3; round++) {
            /* Dirty lines from the previous owner's partition are promoted
               from SLC, checked, then modified by the next core. */
            verify(round - 1, pb, pe);
            barrier();
            fill(round, pb, pe);
            barrier();
            /* 1 MiB pressure exercises eviction in the small-cache baseline. */
            unsigned b = core * (PRESSURE_LINES / CORES),
                     e = b + PRESSURE_LINES / CORES +
                         (core == CORES - 1 ? PRESSURE_LINES % CORES : 0);
            for (unsigned i = b; i < e; i++)
                for (unsigned w = 0; w < 8; w++)
                    pressure[i].word[w] = value(round, i, w);
            barrier();
            verify(round, begin, end);
            for (unsigned i = b; i < e; i++)
                for (unsigned w = 0; w < 8; w++) {
                    errors += pressure[i].word[w] != value(round, i, w);
                    ++checks;
                }
            barrier();
            ++migrations;
        }
    }
    slots[core].errors = errors;
    barrier();
    printf("CORE_RESULT core=%u checks=%llu errors=%llu checksum=%llu handoffs=%u "
           "migration_rounds=%u %s\n",
           core, (unsigned long long)checks, (unsigned long long)errors,
           (unsigned long long)checksum, handoffs, migrations, errors ? "FAIL" : "PASS");
    fflush(stdout);
    barrier();
    if (core == 0) {
        uint64_t total = 0;
        for (unsigned i = 0; i < CORES; i++)
            total += slots[i].errors;

#if CORES == 4
        printf("MULTICORE_RESULT cores=4 mode=%s total_errors=%llu %s\n", mode,
               (unsigned long long)total, total ? "FAIL" : "PASS");
#else
        printf("MULTICORE_RESULT cores=%u mode=%s total_errors=%llu %s\n", (unsigned)CORES, mode,
               (unsigned long long)total, total ? "FAIL" : "PASS");
#endif
        fflush(stdout);
    }
    return errors ? 1 : 0;
}
