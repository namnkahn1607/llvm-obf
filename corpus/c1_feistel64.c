#ifndef ROUNDS
#define ROUNDS 4
#endif
#include "common.h"

static const uint32_t RK[4] = {0x9E3779B9U, 0x85EBCA6BU, 0xC2B2AE35U, 0x27D4EB2FU};

#ifdef KEYGEN
#include <inttypes.h>
#include <stdio.h>

int main(void) {
    uint8_t buf[8];
    if (read(0, buf, sizeof buf) != (ssize_t)sizeof buf)
        return 2;
    uint32_t L = load32(buf + 0), R = load32(buf + 4);
    for (int i = 0; i < ROUNDS; i++) {
        uint32_t F   = (R + RK[i & 3]) ^ ROTL32(R, 5);
        uint32_t tmp = L ^ F;
        L            = R;
        R            = tmp;
    }
    printf("static const uint32_t K[2] = {0x%08" PRIX32 "U, 0x%08" PRIX32 "U};\n", L, R);
    return 0;
}
#else
static const uint32_t K[2] = {0x577E6A58U, 0x45BBB77EU};

__attribute__((noinline)) int check(const uint8_t* buf) {
    uint32_t L = load32(buf + 0), R = load32(buf + 4);
    for (int i = 0; i < ROUNDS; i++) {
        uint32_t F   = (R + RK[i & 3]) ^ ROTL32(R, 5);
        uint32_t tmp = L ^ F;
        L            = R;
        R            = tmp;
    }
    RET_IF(((L ^ K[0]) | (R ^ K[1])) == 0);
}

int main(void) {
    uint8_t buf[8];
    if (read(0, buf, sizeof buf) != (ssize_t)sizeof buf)
        return 2;
    return !check(buf);
}
#endif
