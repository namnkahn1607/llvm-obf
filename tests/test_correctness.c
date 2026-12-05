#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>

__attribute__((noinline)) uint32_t add32(uint32_t a, uint32_t b) { return a + b; }

__attribute__((noinline)) uint64_t add64(uint64_t a, uint64_t b) { return a + b; }

__attribute__((noinline)) uint32_t add32_chain(uint32_t a, uint32_t b, uint32_t c) {
    return (a + b) + c;
}

__attribute__((noinline)) uint64_t add64_chain(uint64_t a, uint64_t b, uint64_t c) {
    return (a + b) + c;
}

static uint64_t splitmix64(uint64_t* state) {
    uint64_t z = (*state += 0x9E3779B97F4A7C15ULL);
    z          = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
    z          = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
    return z ^ (z >> 31);
}

static uint64_t mix64(uint64_t acc, uint64_t val) {
    acc ^= val + 0x9E3779B97F4A7C15ULL + (acc << 6) + (acc >> 2);
    return (acc << 13) | (acc >> 51);
}

int main(void) {
    const uint32_t edge32[] = {
        0u, 1u, 2u, (uint32_t)INT32_MAX, (uint32_t)INT32_MIN, UINT32_MAX - 1u, UINT32_MAX,
    };
    const uint64_t edge64[] = {
        0ULL, 1ULL, 2ULL, (uint64_t)INT64_MAX, (uint64_t)INT64_MIN, UINT64_MAX - 1ULL, UINT64_MAX,
    };

    uint64_t chk32 = 0;
    uint64_t chk64 = 0;

    for (size_t i = 0; i < sizeof(edge32) / sizeof(edge32[0]); ++i) {
        for (size_t j = 0; j < sizeof(edge32) / sizeof(edge32[0]); ++j) {
            chk32 = mix64(chk32, add32(edge32[i], edge32[j]));
            chk64 = mix64(chk64, add64(edge64[i], edge64[j]));
        }
    }

    uint64_t rng = 0xCAFEBABE12345678ULL;
    for (int i = 0; i < 1000; ++i) {
        uint64_t x0 = splitmix64(&rng);
        uint64_t x1 = splitmix64(&rng);
        uint64_t x2 = splitmix64(&rng);

        chk32 = mix64(chk32, add32((uint32_t)x0, (uint32_t)x1));
        chk32 = mix64(chk32, add32_chain((uint32_t)x0, (uint32_t)x1, (uint32_t)x2));

        chk64 = mix64(chk64, add64(x0, x1));
        chk64 = mix64(chk64, add64_chain(x0, x1, x2));
    }

    printf("chk32=0x%016" PRIx64 "\nchk64=0x%016" PRIx64 "\n", chk32, chk64);
    return 0;
}
