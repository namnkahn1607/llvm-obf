#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>

static inline uint32_t rotl32(uint32_t x, unsigned r) { return (x << r) | (x >> (32u - r)); }

static inline uint64_t rotl64(uint64_t x, unsigned r) { return (x << r) | (x >> (64u - r)); }

__attribute__((noinline)) uint32_t add_const32(uint32_t x) { return x + 0x9E3779B9u; }

__attribute__((noinline)) uint64_t add_const64(uint64_t x) { return x + 0x9E3779B97F4A7C15ULL; }

__attribute__((noinline)) uint32_t arx_mix32(uint32_t v0, uint32_t v1, uint32_t rounds) {
    uint32_t sum = 0;
    for (uint32_t i = 0; i < rounds; ++i) {
        sum += 0x9E3779B9u;
        v0 += (rotl32(v1, 7) ^ sum);
        v1 += (rotl32(v0, 11) ^ (sum + i));
    }
    return v0 ^ v1 ^ sum;
}

__attribute__((noinline)) uint64_t arx_mix64(uint64_t v0, uint64_t v1, uint32_t rounds) {
    uint64_t sum = 0;
    for (uint32_t i = 0; i < rounds; ++i) {
        sum += 0x9E3779B97F4A7C15ULL;
        v0 += (rotl64(v1, 13) ^ sum);
        v1 += (rotl64(v0, 29) ^ (sum + (uint64_t)i));
    }
    return v0 ^ v1 ^ sum;
}

static uint64_t mix64(uint64_t acc, uint64_t val) {
    acc ^= val + 0x9E3779B97F4A7C15ULL + (acc << 6) + (acc >> 2);
    return (acc << 13) | (acc >> 51);
}

int main(void) {
    const uint32_t vals32[] = {0u, 1u, (uint32_t)INT32_MAX, (uint32_t)INT32_MIN, UINT32_MAX};
    const uint64_t vals64[] = {0ULL, 1ULL, (uint64_t)INT64_MAX, (uint64_t)INT64_MIN, UINT64_MAX};

    uint64_t chk32 = 0;
    uint64_t chk64 = 0;

    for (size_t i = 0; i < sizeof(vals32) / sizeof(vals32[0]); ++i) {
        chk32 = mix64(chk32, add_const32(vals32[i]));
        chk64 = mix64(chk64, add_const64(vals64[i]));
        for (size_t j = 0; j < sizeof(vals32) / sizeof(vals32[0]); ++j) {
            chk32 = mix64(chk32, arx_mix32(vals32[i], vals32[j], (uint32_t)(i + j + 1)));
            chk64 = mix64(chk64, arx_mix64(vals64[i], vals64[j], (uint32_t)(i + j + 1)));
        }
    }

    printf("arx32=0x%016" PRIx64 "\narx64=0x%016" PRIx64 "\n", chk32, chk64);
    return 0;
}
