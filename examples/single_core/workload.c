#include <stdint.h>
#include <stdio.h>
#define N 32768
static volatile uint64_t a[N];
int main(void) {
    uint64_t sum = 0, expected = 0;
    for (unsigned i = 0; i < N; i++)
        a[i] = (uint64_t)i * 17 + 3;
    for (unsigned p = 0; p < 3; p++)
        for (unsigned i = 0; i < N; i += 8) {
            sum += a[i];
            expected += (uint64_t)i * 17 + 3;
        }
    printf("CHECKSUM actual=%llu expected=%llu %s\n", (unsigned long long)sum,
           (unsigned long long)expected, sum == expected ? "PASS" : "FAIL");
    return sum != expected;
}
