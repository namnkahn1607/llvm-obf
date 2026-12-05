#ifndef ROUNDS
#define ROUNDS 3
#endif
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
        uint64_t na = a + b;
        uint64_t nb = ROTL64(b ^ na, 13);
        a           = nb;
        b           = na;
    }
    printf("static const uint64_t K[2] = {0x%016" PRIX64 "ULL, 0x%016" PRIX64 "ULL};\n", a, b);
    return 0;
}
#else
static const uint64_t K[2] = {0xFD3C86285B03DFB9ULL, 0x3AF9662C291A1B06ULL};

__attribute__((noinline)) int check(const uint8_t* buf) {
    uint64_t a = load64(buf + 0), b = load64(buf + 8);
    for (int i = 0; i < ROUNDS; i++) {
        uint64_t na = a + b;
        uint64_t nb = ROTL64(b ^ na, 13);
        a           = nb;
        b           = na;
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
