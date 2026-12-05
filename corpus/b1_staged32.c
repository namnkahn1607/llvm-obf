#ifndef ROUNDS
#define ROUNDS 64
#endif
#include "common.h"

#ifdef KEYGEN
#include <inttypes.h>
#include <stdio.h>

int main(void) {
    uint8_t buf[12];
    if (read(0, buf, sizeof buf) != (ssize_t)sizeof buf)
        return 2;
    uint32_t w0   = load32(buf + 0);
    uint32_t w1   = load32(buf + 4);
    uint32_t w2   = load32(buf + 8);
    uint32_t acc1 = stage_mix32(w0, 0x9E3779B9U);
    uint32_t acc2 = stage_mix32(w1, acc1);
    uint32_t fin  = stage_mix32(w2, acc2);
    printf("static const uint32_t ACC1  = 0x%08" PRIX32 "U;\n"
           "static const uint32_t ACC2  = 0x%08" PRIX32 "U;\n"
           "static const uint32_t FINAL = 0x%08" PRIX32 "U;\n",
           acc1, acc2, fin);
    return 0;
}
#else
static const uint32_t ACC1  = 0x4D8757F1U;
static const uint32_t ACC2  = 0xBBFAA6D0U;
static const uint32_t FINAL = 0x32F5B110U;

__attribute__((noinline)) int check(const uint8_t* buf) {
    uint32_t w0  = load32(buf + 0);
    uint32_t w1  = load32(buf + 4);
    uint32_t w2  = load32(buf + 8);
    uint32_t acc = stage_mix32(w0, 0x9E3779B9U);
    if (acc != ACC1)
        return 0;
    acc = stage_mix32(w1, acc);
    if (acc != ACC2)
        return 0;
    acc = stage_mix32(w2, acc);
    RET_IF(acc == FINAL);
}

int main(void) {
    uint8_t buf[12];
    if (read(0, buf, sizeof buf) != (ssize_t)sizeof buf)
        return 2;
    return !check(buf);
}
#endif
