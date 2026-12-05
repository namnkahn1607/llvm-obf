#include "common.h"

#ifdef KEYGEN
#include <inttypes.h>
#include <stdio.h>

int main(void) {
    uint8_t buf[16];
    if (read(0, buf, sizeof buf) != (ssize_t)sizeof buf)
        return 2;
    uint64_t a = load64(buf + 0), b = load64(buf + 8);
    for (int i = 0; i < ROUNDS; i++) {
        a += b;
        b ^= a;
        b  = ROTL64(b, 13);
        b += a;
        a ^= b;
        a  = ROTL64(a, 29);
    }
    printf("static const uint64_t K[2] = {0x%016" PRIX64 "ULL, 0x%016" PRIX64 "ULL};\n", a, b);
    return 0;
}
#else
static const uint64_t K[2] = {0x2309FC7CEE89935EULL, 0x7E2909D965B67E6AULL};

__attribute__((noinline)) int check(const uint8_t* buf) {
    uint64_t a = load64(buf + 0), b = load64(buf + 8);
    for (int i = 0; i < ROUNDS; i++) {
        a += b;
        b ^= a;
        b  = ROTL64(b, 13);
        b += a;
        a ^= b;
        a  = ROTL64(a, 29);
    }
    RET_IF(((a ^ K[0]) | (b ^ K[1])) == 0);
}

int main(void) {
    uint8_t buf[16];
    if (read(0, buf, sizeof buf) != (ssize_t)sizeof buf)
        return 2;
    return !check(buf);
}
#endif
