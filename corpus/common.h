#ifndef CORPUS_COMMON_H
#define CORPUS_COMMON_H

#include <stdint.h>
#include <string.h>
#include <unistd.h>

#ifndef ROUNDS
#define ROUNDS 4
#endif

#define ROTL32(x, r) (((x) << (r)) | ((x) >> (32 - (r))))
#define ROTL64(x, r) (((x) << (r)) | ((x) >> (64 - (r))))

// Force SimplifyCFG under default<O2> to keep a real br i1 fork instead of flattening to zext.
static volatile int g_sink = 0;
#define RET_IF(cond)                                                                               \
    do {                                                                                           \
        if (cond) {                                                                                \
            g_sink = 1;                                                                            \
            return 1;                                                                              \
        }                                                                                          \
        return 0;                                                                                  \
    } while (0)

static inline uint32_t load32(const uint8_t* p) {
    uint32_t v;
    memcpy(&v, p, 4);
    return v;
}

static inline uint64_t load64(const uint8_t* p) {
    uint64_t v;
    memcpy(&v, p, 8);
    return v;
}

// Per-stage bijective mixer (x ^= x >> r is invertible over unsigned fixed-width integers).
static inline uint32_t stage_mix32(uint32_t x, uint32_t k) {
    for (int i = 0; i < ROUNDS; i++) {
        x += k;
        x ^= (x >> 13);
        x = ROTL32(x, 7);
    }
    return x;
}

static inline uint64_t stage_mix64(uint64_t x, uint64_t k) {
    for (int i = 0; i < ROUNDS; i++) {
        x += k;
        x ^= (x >> 29);
        x = ROTL64(x, 13);
    }
    return x;
}

#endif
