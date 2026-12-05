#define _POSIX_C_SOURCE 199309L
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

extern int check(const uint8_t* buf);

static int decode_hex(const char* hex, uint8_t* out, size_t max_len) {
    size_t len = strlen(hex);
    if (len == 0 || (len % 2) != 0 || (len / 2) > max_len)
        return -1;
    for (size_t i = 0; i < len / 2; ++i) {
        unsigned int byte = 0;
        if (sscanf(hex + 2 * i, "%2x", &byte) != 1)
            return -1;
        out[i] = (uint8_t)byte;
    }
    return (int)(len / 2);
}

static uint64_t now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ULL + (uint64_t)ts.tv_nsec;
}

int main(int argc, char** argv) {
    if (argc != 4) {
        fprintf(stderr, "Usage: %s <hex_input> <iters> <batches>\n", argv[0]);
        return 2;
    }

    uint8_t buf[64];
    memset(buf, 0, sizeof(buf));
    if (decode_hex(argv[1], buf, sizeof(buf)) < 0) {
        fprintf(stderr, "Invalid hex input\n");
        return 2;
    }

    long iters   = strtol(argv[2], NULL, 10);
    int  batches = (int)strtol(argv[3], NULL, 10);
    if (iters <= 0 || batches <= 0) {
        fprintf(stderr, "iters and batches must be > 0\n");
        return 2;
    }

    long warmup = iters / 10;
    if (warmup < 1000)
        warmup = 1000;
    long warm_ok = 0;
    for (long i = 0; i < warmup; ++i) {
        const uint8_t* p = buf;
        asm volatile("" : "+r"(p) : : "memory");
        warm_ok += check(p);
    }
    if (warm_ok != warmup) {
        fprintf(stderr, "Warmup check failed: ok=%ld expected=%ld\n", warm_ok, warmup);
        return 1;
    }

    for (int b = 0; b < batches; ++b) {
        long     ok = 0;
        uint64_t t0 = now_ns();
        for (long i = 0; i < iters; ++i) {
            const uint8_t* p = buf;
            asm volatile("" : "+r"(p) : : "memory");
            ok += check(p);
        }
        uint64_t t1 = now_ns();
        if (ok != iters) {
            fprintf(stderr, "Batch %d check failed: ok=%ld expected=%ld\n", b, ok, iters);
            return 1;
        }
        printf("%.6f\n", (double)(t1 - t0) / (double)iters);
    }
    return 0;
}
