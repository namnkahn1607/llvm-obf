#ifndef ROUNDS
#define ROUNDS 4
#endif
#include "common.h"

#ifdef KEYGEN
#include <inttypes.h>
#include <stdio.h>

int main(void) {
    uint8_t buf[16];
    if (read(0, buf, sizeof buf) != (ssize_t)sizeof buf)
        return 2;
    uint32_t a = load32(buf + 0), b = load32(buf + 4);
    uint32_t c = load32(buf + 8), d = load32(buf + 12);
    for (int i = 0; i < ROUNDS; i++) {
        a += b;
        d ^= a;
        d  = ROTL32(d, 7);
        c += d;
        b ^= c;
        b  = ROTL32(b, 13);
    }
    printf("static const uint32_t SUM_K = 0x%08" PRIX32 "U;\n", a + b + c + d);
    return 0;
}
#else
static const uint32_t SUM_K = 0xE27A2A78U;

__attribute__((noinline)) int check(const uint8_t* buf) {
    uint32_t a = load32(buf + 0), b = load32(buf + 4);
    uint32_t c = load32(buf + 8), d = load32(buf + 12);
    for (int i = 0; i < ROUNDS; i++) {
        a += b;
        d ^= a;
        d  = ROTL32(d, 7);
        c += d;
        b ^= c;
        b  = ROTL32(b, 13);
    }
    RET_IF((a + b + c + d) == SUM_K);
}

int main(void) {
    uint8_t buf[16];
    if (read(0, buf, sizeof buf) != (ssize_t)sizeof buf)
        return 2;
    return !check(buf);
}
#endif
