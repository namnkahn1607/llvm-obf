# Report 06 — Early Experiment: `optnone`-Skip & Fold-Away

## Metadata
- **Schedule Row**: `optnone`-skip & fold-away (Core, Week 2 branch gate)
- **Status**: Done (reproduced and verified)
- **Produced / Referenced Artifacts**:
  - Pass source: [`src/mba_pass.cpp`](../src/mba_pass.cpp)
  - Test C source: [`tests/sanity.c`](../tests/sanity.c)
  - Clean raw IR (no `optnone`): [`tests/sanity_raw.ll`](../tests/sanity_raw.ll)
  - Post-pass IR: [`tests/sanity_raw_out.ll`](../tests/sanity_raw_out.ll)
  - Post-`default<O2>` IR: [`tests/sanity_O2_test.ll`](../tests/sanity_O2_test.ll)
- **Environment**:
  - OS: `Linux 6.6.87.2-microsoft-standard-WSL2 x86_64 GNU/Linux`
  - `clang-18`: `Ubuntu clang version 18.1.3 (1ubuntu1)` (`x86_64-pc-linux-gnu`)
  - `opt-18` / `llc-18`: `Ubuntu LLVM version 18.1.3` (Host CPU: `alderlake`)
  - `objdump`: `GNU objdump (GNU Binutils for Ubuntu) 2.42`

## Clues
- From [`.agent/topic.md`](../.agent/topic.md) and [`.agent/schedule.md`](../.agent/schedule.md), before implementing the full ~150–200 LOC pass, an early experiment must resolve the Branch A vs. Branch B pipeline decision:
  1. **Branch A vs. Branch B (`optnone`-skip)**: Does `opt-18 -load-pass-plugin=... -passes="mba"` skip functions marked `optnone` (emitted by `clang-18 -O0`), or does `static bool isRequired() { return true; }` force execution?
  2. **Fold-away risk**: When optimization (`default<O2>`) or backend lowering (`llc-18 -O2`) runs on non-`optnone` IR, does LLVM simplify an MBA expression back into the original single instruction?
- [`src/mba_pass.cpp`](../src/mba_pass.cpp) currently implements a read-only skeleton `MbaPass` inheriting `PassInfoMixin<MbaPass>` with `static bool isRequired() { return true; }` that counts integer `Add` instructions (`Changed = false`).
- [`tests/sanity.c`](../tests/sanity.c) defines two test functions (replacing an earlier `check` function used during initial exploration):
  - `test_mba_add(a, b)`: hand-authored linear MBA `(a ^ b) + 2 * (a & b)`.
  - `test_mba_sub(a, b)`: algebraic identity `(a + ~b) + 1`, acting as a positive control expected to fold to `sub`.

## Actions Taken

### Part A — `optnone` Attribution & Pass Execution Check
Verified that `-O0` emits `optnone`, that `MbaPass` (`isRequired() == true`) visits `optnone` functions, and that `default<O2>` refuses to optimize `optnone` functions:
```bash
clang-18 -S -emit-llvm -O0 tests/sanity.c -o /tmp/sanity_O0.ll
grep -E "define|attributes #0" /tmp/sanity_O0.ll
opt-18 -load-pass-plugin=./build/MbaPass.so -passes="mba" -S /tmp/sanity_O0.ll -o /tmp/sanity_out_O0.ll
opt-18 -passes="default<O2>" -S /tmp/sanity_O0.ll -o /tmp/sanity_O0_O2.ll
```

### Part B — Clean IR Generation, Skeleton Pass, & `default<O2>` Fold-Away Check
Generated IR without `optnone` via `-O1 -Xclang -disable-llvm-passes`, ran `MbaPass`, ran `default<O2>`, and verified exact reproducibility against the committed `.ll` files in `tests/`:
```bash
clang-18 -S -emit-llvm -O1 -Xclang -disable-llvm-passes tests/sanity.c -o /tmp/sanity_raw.ll
opt-18 -load-pass-plugin=./build/MbaPass.so -passes="mba" -S /tmp/sanity_raw.ll -o /tmp/sanity_raw_out.ll
opt-18 -passes="default<O2>" -S /tmp/sanity_raw_out.ll -o /tmp/sanity_O2_test.ll
diff -u tests/sanity_raw.ll /tmp/sanity_raw.ll
diff -u tests/sanity_raw_out.ll /tmp/sanity_raw_out.ll
diff -u tests/sanity_O2_test.ll /tmp/sanity_O2_test.ll
```

### Part C — Backend Codegen Survival Check (`llc-18 -O2` + `objdump`)
Lowered [`tests/sanity_O2_test.ll`](../tests/sanity_O2_test.ll) to an x86-64 object file and disassembled it (see [methodology-risks.md](methodology-risks.md#risk-1-compilation-pipeline--baseline-confounding--end-to-end-survival-verification)):
```bash
llc-18 -O2 -filetype=obj tests/sanity_O2_test.ll -o /tmp/sanity_O2_test.o
objdump -d -M intel /tmp/sanity_O2_test.o
```

## Results & Conclusions

1. **`optnone` blocks `default<O2>`, while `MbaPass` (`isRequired() == true`) still runs on `optnone` IR (Part A).**
   - `clang-18 -O0` attached `optnone` in `attributes #0`:
     `attributes #0 = { noinline nounwind optnone uwtable ... }`
   - Running `opt-18 -passes="default<O2>"` on `-O0` IR left `@test_mba_sub` completely unpromoted and unfolded (`alloca` / `store` / `load` / `xor i32 %6, -1` / `add i32 %5, %7` / `add i32 %8, 1`). This empirically confirms why `optnone` must be stripped (`-O1 -Xclang -disable-llvm-passes`) before testing optimizer fold-away.
   - Running `opt-18 -load-pass-plugin=./build/MbaPass.so -passes="mba"` on the `-O0` IR produced:
     ```text
     [MbaPass] Visiting function: test_mba_add
     [MbaPass] Found 1 integer Add instructions.
     [MbaPass] Visiting function: test_mba_sub
     [MbaPass] Found 2 integer Add instructions.
     ```

2. **Under `default<O2>` on non-`optnone` IR, the positive control folds while the linear MBA identity survives (Part B).**
   - Re-running Part B reproduced [`tests/sanity_raw.ll`](../tests/sanity_raw.ll) identically and reproduced [`tests/sanity_raw_out.ll`](../tests/sanity_raw_out.ll) and [`tests/sanity_O2_test.ll`](../tests/sanity_O2_test.ll) with zero differences outside the `; ModuleID = ...` header comment.
   - In [`tests/sanity_O2_test.ll`](../tests/sanity_O2_test.ll):
     - `test_mba_sub` (`(a + ~b) + 1`) folded to a single instruction: `sub i32 %0, %1`.
     - `test_mba_add` (`(a ^ b) + 2 * (a & b)`) survived `default<O2>` as 4 operations (with `mul i32 2, %10` canonicalized to `shl i32 %4, 1`):
       ```llvm
       %3 = xor i32 %1, %0
       %4 = and i32 %1, %0
       %5 = shl i32 %4, 1
       %6 = add i32 %5, %3
       ret i32 %6
       ```

3. **The linear MBA identity also survives x86-64 `llc-18 -O2` lowering (Part C).**
   - `objdump -d -M intel` on the compiled object produced:
     ```asm
     0000000000000000 <test_mba_add>:
        0:   89 f0                   mov    eax,esi
        2:   31 f8                   xor    eax,edi
        4:   21 fe                   and    esi,edi
        6:   8d 04 70                lea    eax,[rax+rsi*2]
        9:   c3                      ret

     0000000000000010 <test_mba_sub>:
       10:   89 f8                   mov    eax,edi
       12:   29 f0                   sub    eax,esi
       14:   c3                      ret
     ```
   - `test_mba_add` retains the bitwise `xor` and `and` followed by scaled `lea` (`shl 1` + `add` fused into `[rax+rsi*2]`) rather than collapsing back to `add eax, edi`, while `test_mba_sub` lowers to `sub eax, esi`.

4. **Branch Decision: Provisional Branch A.**
   - `isRequired() == true` is sufficient for `MbaPass` to execute on `-O0` (`optnone`) functions under `opt-18`, and the tested linear MBA form survives both `default<O2>` and `llc-18 -O2`.

## Caveats / Handoff
- **No negative control for `isRequired()`**: We verified that `MbaPass` runs *with* `static bool isRequired() { return true; }`; we did not test omitting `isRequired()` (default `false`) to verify whether the New Pass Manager skips custom `opt -passes="mba"` plugins on `optnone` functions.
- **Skeleton pass only**: [`src/mba_pass.cpp`](../src/mba_pass.cpp) does not yet rewrite IR (`Changed = false`); `test_mba_add` in [`tests/sanity.c`](../tests/sanity.c) was hand-written C.
- **Scope limit on fold-away conclusion**: Only one linear MBA identity over two unknown arguments `(a, b)` was tested. Constant-operand MBA (`x + C`), polynomial MBA, and opaque constants have **not** yet been tested against `default<O2>` or `llc-18 -O2`. When implementing those rewrites in Row 07 / Row 08, re-run this `.ll` diff + `objdump` check; if `default<O2>` folds any of them, either run `default<O2>` *before* `mba` or adopt the 3-stage pipeline (`clang -O1 -Xclang -disable-llvm-passes` → `opt` → `llc`) uniformly across all configurations.
