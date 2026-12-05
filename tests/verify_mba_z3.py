"""Formal QF_BV equivalence check for MbaPass identities and inverse coefficients."""

import sys
import time

import z3


def mod_inv64(a: int) -> int:
    mask = (1 << 64) - 1
    x = a & mask
    for _ in range(5):
        x = (x * (2 - a * x)) & mask
    return x


def derive_coeffs(bits: int, a2: int, a1: int, a0: int) -> tuple[int, int, int, int]:
    """Match C++ uint64_t arithmetic in src/mba_pass.cpp, truncated to `bits`."""
    mask64 = (1 << 64) - 1
    mask = (1 << bits) - 1
    inv = mod_inv64(a1)
    inv3_a2 = (inv * inv * inv * a2) & mask64
    b2 = ((0 - inv3_a2) & mask64) & mask
    b1 = ((inv + 2 * a0 * inv3_a2) & mask64) & mask
    b0 = (((0 - a0 * inv) - (a0 * a0 * inv3_a2)) & mask64) & mask
    return inv & mask, b2, b1, b0


def check_unsat(label: str, cond: z3.BoolRef) -> bool:
    t0 = time.perf_counter()
    solver = z3.Solver()
    solver.set("timeout", 10000)
    solver.add(cond)
    res = solver.check()
    dt = time.perf_counter() - t0
    print(f"{label}: {res} ({dt:.4f}s)")
    if res != z3.unsat:
        if res == z3.sat:
            print(f"  COUNTEREXAMPLE: {solver.model()}")
        return False
    return True


def main() -> int:
    configs = [
        (32, 0x2B5A0000, 0xD101B55B, 0x5EED1234),
        (64, 0x2B5A000000000000, 0xD101B55B13371337, 0x5EED1234CAFEBABE),
    ]
    all_ok = True

    def poly(v, c2: int, c1: int, c0: int):
        return ((c2 * v) + c1) * v + c0

    for bits, a2, a1, a0 in configs:
        mask = (1 << bits) - 1
        inv, b2, b1, b0 = derive_coeffs(bits, a2, a1, a0)
        assert (a1 * inv) & mask == 1, f"{bits}-bit modular inverse mismatch"
        print(
            f"[{bits}-bit] a2=0x{a2:x} a1=0x{a1:x} a0=0x{a0:x} -> "
            f"b2=0x{b2:x} b1=0x{b1:x} b0=0x{b0:x}"
        )

        x, a, b = z3.BitVecs("x a b", bits)
        lin = (a ^ b) + ((a & b) << 1)
        opaque_z = (a & ~b) + (~a & b) + (a & b) + ~(a | b) + 1
        res = poly(poly(x, a2, a1, a0), b2, b1, b0)

        all_ok &= check_unsat(f"[{bits}-bit] linear_add == a + b", lin != a + b)  # pyright: ignore
        all_ok &= check_unsat(f"[{bits}-bit] opaque_zero == 0", opaque_z != 0)  # pyright: ignore
        all_ok &= check_unsat(f"[{bits}-bit] finv(f(x)) == x", res != x)  # pyright: ignore

    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
