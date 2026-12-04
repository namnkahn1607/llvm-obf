#include <stdint.h>

uint32_t test_mba_add(uint32_t a, uint32_t b) { return (a ^ b) + 2 * (a & b); }

uint32_t test_mba_sub(uint32_t a, uint32_t b) { return (a + ~b) + 1; }
