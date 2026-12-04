#include <stdint.h>

uint32_t check(uint32_t a, uint32_t b) {
    uint32_t sum = a + b;
    uint32_t opt = (a ^ b) + 2 * (a ^ b);
    return sum ^ opt;
}
