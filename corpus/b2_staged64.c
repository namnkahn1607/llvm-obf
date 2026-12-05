#ifndef ROUNDS
#define ROUNDS 32
#endif
#include "common.h"

#ifdef KEYGEN
#include <inttypes.h>
#include <stdio.h>

int main(void) {
    uint8_t buf[32];
    if (read(0, buf, sizeof buf) != (ssize_t)sizeof buf)
        return 2;
    uint64_t w0   = load64(buf + 0);
    uint64_t w1   = load64(buf + 8);
    uint64_t w2   = load64(buf + 16);
    uint64_t w3   = load64(buf + 24);
    uint64_t acc1 = stage_mix64(w0, 0x9E3779B97F4A7C15ULL);
    uint64_t acc2 = stage_mix64(w1, acc1);
    uint64_t acc3 = stage_mix64(w2, acc2);
    uint64_t fin  = stage_mix64(w3, acc3);
    printf("static const uint64_t ACC1  = 0x%016" PRIX64 "ULL;\n"
           "static const uint64_t ACC2  = 0x%016" PRIX64 "ULL;\n"
           "static const uint64_t ACC3  = 0x%016" PRIX64 "ULL;\n"
           "static const uint64_t FINAL = 0x%016" PRIX64 "ULL;\n",
           acc1, acc2, acc3, fin);
    return 0;
}
#else
static const uint64_t ACC1  = 0x03308F56F1F5463FULL;
static const uint64_t ACC2  = 0xCD76066ED83439C2ULL;
static const uint64_t ACC3  = 0x07E88125409F0F5DULL;
static const uint64_t FINAL = 0xB11C74987789F1E5ULL;

__attribute__((noinline)) int check(const uint8_t* buf) {
    uint64_t w0  = load64(buf + 0);
    uint64_t w1  = load64(buf + 8);
    uint64_t w2  = load64(buf + 16);
    uint64_t w3  = load64(buf + 24);
    uint64_t acc = stage_mix64(w0, 0x9E3779B97F4A7C15ULL);
    if (acc != ACC1)
        return 0;
    acc = stage_mix64(w1, acc);
    if (acc != ACC2)
        return 0;
    acc = stage_mix64(w2, acc);
    if (acc != ACC3)
        return 0;
    acc = stage_mix64(w3, acc);
    RET_IF(acc == FINAL);
}

int main(void) {
    uint8_t buf[32];
    if (read(0, buf, sizeof buf) != (ssize_t)sizeof buf)
        return 2;
    return !check(buf);
}
#endif
