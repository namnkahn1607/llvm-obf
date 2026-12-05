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
        a ^= c;
        d += b;
    }
    printf("static const uint32_t K[4] = {0x%08" PRIX32 "U, 0x%08" PRIX32 "U, 0x%08" PRIX32
           "U, 0x%08" PRIX32 "U};\n",
           a, b, c, d);
    return 0;
}
#else
static const uint32_t K[4] = {0x75D8680DU, 0x33A40F6CU, 0xACB6DC91U, 0xED6D4944U};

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
        a ^= c;
        d += b;
    }
    RET_IF(((a ^ K[0]) | (b ^ K[1]) | (c ^ K[2]) | (d ^ K[3])) == 0);
}

int main(void) {
    uint8_t buf[16];
    if (read(0, buf, sizeof buf) != (ssize_t)sizeof buf)
        return 2;
    return !check(buf);
}
#endif
