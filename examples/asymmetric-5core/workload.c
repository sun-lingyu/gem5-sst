#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>

int main(int argc, char **argv) {
    if (argc < 3)
        return 2;
    unsigned core = atoi(argv[1]);
    volatile uint64_t *base = (volatile uint64_t *)(0x100000000ULL + core * 64);
    const unsigned stride = (1U << 20) / sizeof(*base);
    for (unsigned i = 0; i < 16; ++i)
        base[i * stride] = (core + 1) * 100 + i;
    for (unsigned round = 0; round < 16; ++round)
        for (unsigned i = 0; i < 16; ++i)
            if (base[i * stride] != (core + 1) * 100 + i)
                return 1;
    printf("CONFLICT core=%u PASS\n", core);
    return 0;
}
