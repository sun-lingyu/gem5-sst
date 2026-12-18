#include <stdint.h>
#include <stdio.h>
#define N 32768
#define M 131072
static volatile uint64_t data[N], pressure[M];
int main(void) {
    uint64_t sum = 0, expected = 0;
    for (unsigned i = 0; i < N; i++)
        data[i] = (uint64_t)i * 17 + 3;
    /* Repeated dirty promotions, then >SLC capacity pressure forcing writeback. */
    for (unsigned round = 0; round < 2; round++) {
        for (unsigned pass = 0; pass < 2; pass++)
            for (unsigned i = 0; i < N; i += 8) {
                sum += data[i];
                expected += (uint64_t)i * 17 + 3;
            }
        for (unsigned i = 0; i < M; i++)
            pressure[i] = (uint64_t)i + round + 1;
        for (unsigned i = 0; i < N; i += 8) {
            sum += data[i];
            expected += (uint64_t)i * 17 + 3;
        }
    }
    for (unsigned i = 0; i < M; i += 8) {
        sum += pressure[i];
        expected += (uint64_t)i + 2;
    }
    printf("CHECKSUM actual=%llu expected=%llu %s\n", (unsigned long long)sum,
           (unsigned long long)expected, sum == expected ? "PASS" : "FAIL");
    return sum != expected;
}
