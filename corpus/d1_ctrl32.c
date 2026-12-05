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
        a ^= ROTL32(b, 7);
        b ^= ROTL32(c, 11);
        c ^= ROTL32(d, 17);
        d ^= ROTL32(a, 23);
    }
    printf("static const uint32_t K_AB = 0x%08" PRIX32 "U;\n"
           "static const uint32_t K[3] = {0x%08" PRIX32 "U, 0x%08" PRIX32 "U, 0x%08" PRIX32
           "U};\n",
           a + b, b, c, d);
    return 0;
}
#else
static const uint32_t K_AB = 0x177815F0U;
static const uint32_t K[3] = {0x5189815EU, 0xD5EA929AU, 0x8A82C6D5U};

__attribute__((noinline)) int check(const uint8_t* buf) {
    uint32_t a = load32(buf + 0), b = load32(buf + 4);
    uint32_t c = load32(buf + 8), d = load32(buf + 12);
    for (int i = 0; i < ROUNDS; i++) {
        a ^= ROTL32(b, 7);
        b ^= ROTL32(c, 11);
        c ^= ROTL32(d, 17);
        d ^= ROTL32(a, 23);
    }
    RET_IF((((a + b) ^ K_AB) | (b ^ K[0]) | (c ^ K[1]) | (d ^ K[2])) == 0);
}

int main(void) {
    uint8_t buf[16];
    if (read(0, buf, sizeof buf) != (ssize_t)sizeof buf)
        return 2;
    return !check(buf);
}
#endif
