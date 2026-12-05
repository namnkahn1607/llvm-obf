# Report 07 — MBA + Opaque-Constant Pass & Correctness Verification

## Metadata
- **Schedule Row**: MBA + opaque-constant pass, correctness test (Core, Week 2)
- **Status**: Done
- **Produced / Referenced Artifacts**:
  - Pass implementation: [`src/mba_pass.cpp`](../src/mba_pass.cpp)
  - Shared module plugin: `build/MbaPass.so`
  - Z3 `QF_BV` equivalence oracle: [`tests/verify_mba_z3.py`](../tests/verify_mba_z3.py)
  - 32/64-bit runtime test suite: [`tests/test_correctness.c`](../tests/test_correctness.c)
- **Environment**:
  - Python `.venv` with `z3-solver` for formal `QF_BV` equivalence checks.

## Clues
- From [06-optnone-fold-away.md](06-optnone-fold-away.md), `MbaPass` uses `static bool isRequired() { return true; }` and a linear MBA `(a ^ b) + ((a & b) << 1)` survives `default<O2>` and `llc-18 -O2`.
- Pre-implementation empirical probes established three design requirements:
  1. **Pipeline ordering**: Running `default<O2>` *after* an opaque-zero rewrite folds `(a | b) + (a & b) -> a + b` and cancels `+(a+b)` / `-(a+b)`, while obfuscating induction variables before `-O2` also blocks SCEV loop optimization. Running `default<O2>` **once before** the pass gives all configurations an identical `-O2` SSA baseline and prevents post-pass IR fold-away.
  2. **Distinct opaque zero**: Using the 4-minterm null-space identity $Z(a, b) = (a \land \neg b) + (\neg a \land b) + (a \land b) + \neg(a \lor b) + 1 \equiv 0 \pmod{2^n}$ avoids sharing terms with `mba-linear`.
  3. **PIE linking**: Ubuntu `clang-18` links PIE executables by default, so `llc-18` requires `-relocation-model=pic` when lowering `.ll` to `.o`.

## Actions Taken

### 1. Pass Implementation & Clean Build
Implemented all 4 modes (`mba-linear`, `mba-opaque`, `mba-poly`, `mba-combined`) in [`src/mba_pass.cpp`](../src/mba_pass.cpp) with two-phase `WorkList` collection, deferred `eraseFromParent()`, `i32`/`i64` bitwidth guard, poison-free (`nsw`/`nuw`-dropped) Horner polynomial lowering, and `uint64_t` modular inverse calculation:
```bash
cmake -B build && cmake --build build
```

### 2. Formal `QF_BV` Equivalence Proof (32-bit & 64-bit)
Verified all algebraic components and derived inverse polynomial coefficients in [`tests/verify_mba_z3.py`](../tests/verify_mba_z3.py):
```bash
.venv/bin/python tests/verify_mba_z3.py
```

### 3. End-to-End 4-Step Pipeline Correctness & `objdump` Survival Check
Compiled [`tests/test_correctness.c`](../tests/test_correctness.c) (covering $7 \times 7$ boundary pairs + 1000 deterministic SplitMix64 pairs/triples for `add32`, `add64`, `add32_chain`, and `add64_chain`) through the unified 4-step pipeline (`default<O2>` before pass, `llc-18 -O2 -relocation-model=pic` after pass):
```bash
PLUGIN_SO=./build/MbaPass.so
clang-18 -S -emit-llvm -O1 -Xclang -disable-llvm-passes tests/test_correctness.c -o /tmp/test_raw.ll
opt-18 -passes="default<O2>" -S /tmp/test_raw.ll -o /tmp/test_opt.ll

llc-18 -O2 -relocation-model=pic -filetype=obj /tmp/test_opt.ll -o /tmp/test_none.o
clang-18 /tmp/test_none.o -o /tmp/test_none
/tmp/test_none > /tmp/out_none.txt
objdump -d -M intel --disassemble=add32 /tmp/test_none.o > /tmp/asm32_none.txt
objdump -d -M intel --disassemble=add64 /tmp/test_none.o > /tmp/asm64_none.txt

for mode in mba-linear mba-opaque mba-poly mba-combined; do
  opt-18 -load-pass-plugin="$PLUGIN_SO" -passes="$mode" -S /tmp/test_opt.ll -o /tmp/test_${mode}.ll
  llc-18 -O2 -relocation-model=pic -filetype=obj /tmp/test_${mode}.ll -o /tmp/test_${mode}.o
  clang-18 /tmp/test_${mode}.o -o /tmp/test_${mode}
  /tmp/test_${mode} > /tmp/out_${mode}.txt
  diff -u /tmp/out_none.txt /tmp/out_${mode}.txt
  objdump -d -M intel --disassemble=add32 /tmp/test_${mode}.o > /tmp/asm32_${mode}.txt
  objdump -d -M intel --disassemble=add64 /tmp/test_${mode}.o > /tmp/asm64_${mode}.txt
done
```

## Results & Conclusions

1. **Zero-warning plugin build**: `cmake --build build` built `build/MbaPass.so` cleanly with 0 warnings under `-Wall -Wextra -fno-rtti`.
2. **Z3 `QF_BV` equivalence proven for all components (32-bit & 64-bit)**:
   - Derived constants:
     - **32-bit**: `(a2, a1, a0) = (0x2b5a0000, 0xd101b55b, 0x5eed1234)` $\rightarrow$ `(b2, b1, b0) = (0xf1220000, 0x33bf72d3, 0xa892d724)`
     - **64-bit**: `(a2, a1, a0) = (0x2b5a000000000000, 0xd101b55b13371337, 0x5eed1234cafebabe)` $\rightarrow$ `(b2, b1, b0) = (0xd76a000000000000, 0xd2d9802e29bd1287, 0xb25c77c6be4429ce)`
   - All 6 checks (`linear_add == a + b`, `opaque_zero == 0`, `finv(f(x)) == x` for 32-bit and 64-bit) returned `unsat` in `0.0008s`–`0.2173s`.
3. **100% runtime equivalence across all 5 configurations**:
   - Baseline `none` printed `chk32=0xb9f145763ad97ec8`, `chk64=0x3ee6035a23d45355`.
   - `mba-linear`, `mba-opaque`, `mba-poly`, and `mba-combined` each transformed 1 add in `add32`/`add64`, 2 adds in `add32_chain`/`add64_chain`, and 24 adds in `main`, and produced byte-for-byte identical stdout checksums (`diff -u` empty).
4. **All 5 modes produce distinct machine code through `llc-18 -O2 -relocation-model=pic`**:

   | Mode | `add32` Insns | `add32` SHA-256 prefix | `add64` Insns | `add64` SHA-256 prefix |
   | --- | ---: | --- | ---: | --- |
   | `none` | 2 | `2903325cb0f7` | 2 | `9e788572fecf` |
   | `mba-linear` | 5 | `4d9003c6959c` | 5 | `6aa70754c004` |
   | `mba-opaque` | 15 | `a734a1f112a1` | 15 | `792647521108` |
   | `mba-poly` | 13 | `e6af9da2eb60` | 25 | `14f7e2994d3a` |
   | `mba-combined` | 24 | `a10da83fc77e` | 36 | `45720868dccf` |

   - Unique `sha256` count across the 5 modes: **5/5** for `add32` and **5/5** for `add64`.
   - In `mba-opaque` and `mba-combined`, `SelectionDAG`/`DAGCombiner` partially simplified `(a & ~b) + (~a & b)` inside $Z(a, b)$ (`xor`, `not`, `and`, `xor`) and in `mba-combined` folded $Z$'s `+1` into `a0` (`0x5eed1234 -> 0x5eed1235`), while preserving the full opaque-zero perturbation structure (`15` insns vs `2` in `none` and `5` in `mba-linear`; `24` insns vs `13` in `mba-poly`).

## Caveats / Handoff
- **Whole-function `add` coverage**: `MbaPass` currently transforms every `i32`/`i64` `add` in a module (e.g., 24 loop/PRNG adds in `main` of `test_correctness.c`), not only challenge-logic adds. That matches the current scope, though it will also inflate non-challenge helper/setup `add`s unless restricted later.
- **Theorem 3 quadratic term property**: Because $a_2^2 \equiv 0 \pmod{2^n}$ forces $a_2$ to be a multiple of $2^{16}$ (32-bit) or $2^{32}$ (64-bit), $a_2 x^2$ only depends on the lower half of $x$ and only affects the upper half of $f(x)$. Account for this when interpreting solver timings in Row 12 / Row 14.
- **Next step (Row 08)**: Formalize the build/verify script and `.ll` diff + `objdump` verification pipeline for downstream challenge compilation.
