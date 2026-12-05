# Methodology Risks & Empirical Safeguards

This document records four engineering and methodology risks identified before implementing the full obfuscation pass, challenge corpus, and `angr` evaluation harness. Rather than relying on assumptions about compiler or solver behavior, every mitigation specifies an **empirical check** to confirm behavior on the actual toolchain.

---

## Risk 1: Compilation Pipeline & Baseline Confounding + End-to-End Survival Verification

### Problem
1. **Confounded baselines**: Comparing a `none` baseline compiled with one optimization/IR pipeline (e.g., `-O0` `alloca`-heavy IR with `optnone`) against obfuscated binaries compiled with another (e.g., `-O1`/`-O2` promoted SSA IR) confounds binary size, runtime overhead, and `angr` `step_duration`. Observed differences could stem from `mem2reg` or register allocation rather than MBA/opaque constants.
2. **Incomplete survival checks**: Survival through LLVM IR `opt-18` does not guarantee survival through backend instruction selection (`llc-18` `SelectionDAG` / `DAGCombiner`), which performs independent peephole simplifications.

### Mitigation & Empirical Checks
- **Uniform pipeline across all 5 configurations** (`none`, `mba-linear`, `mba-opaque`, `mba-poly`, `mba-combined`): Compile every configuration through the **exact same pipeline and optimization level**, toggling only the custom pass flags.
- **Two-stage survival verification for every rewrite family**: Whenever a new transformation family is added (linear MBA, polynomial MBA, opaque constants, constant-operand MBA such as `x + C`), verify empirically that it survives:
  1. **IR optimization**: `opt-18` diff before and after `default<O2>` (on IR without `optnone`).
  2. **Machine-code lowering**: `llc-18 -O2 -filetype=obj` followed by `objdump -d -M intel`.
- **Pipeline ordering fallback**: If post-pass `default<O2>` folds away opaque constants or constant-operand MBA expressions, evaluate two alternatives experimentally before committing:
  - Running `default<O2>` *before* the custom `mba` pass (so the baseline is already `-O2`-optimized SSA IR and the pass runs last before `llc`), or
  - Using the 3-stage pipeline (`clang -O1 -Xclang -disable-llvm-passes` → `opt` → `llc`) without post-pass `-O2` across all 5 configurations.

### Current Empirical Status
- Verified on all 4 pass modes (`mba-linear`, `mba-opaque`, `mba-poly`, `mba-combined`) plus `none` in [07-mba-opaque-pass.md](07-mba-opaque-pass.md) using the unified 4-step pipeline (`default<O2>` once before pass, then `llc-18 -O2 -relocation-model=pic`): all 5 modes produce 5 distinct `add32` and 5 distinct `add64` x86-64 machine-code sequences.
- Note from [06-optnone-fold-away.md](06-optnone-fold-away.md) & [07-mba-opaque-pass.md](07-mba-opaque-pass.md): running `default<O2>` *after* `mba-opaque` would fold `(a | b) + (a & b)` and cancel `Z`; running `default<O2>` *before* the pass prevents IR fold-away while giving every configuration an identical `-O2` SSA baseline.

---

## Risk 2: Missing Semantic-Equivalence Oracle for the Obfuscation Pass

### Problem
Disassembly (`objdump -d`) only confirms that an obfuscated expression *survived* lowering; it does not verify that the rewritten code is *semantically equivalent* to the original function. A bit-width mismatch, signed/unsigned overflow discrepancy, or wrong coefficient in a polynomial MBA or opaque constant can turn a valid challenge `unsat` or alter its solution—producing false timeouts or invalid measurements in `angr`.

### Mitigation & Empirical Checks
1. **Formal rule verification (`QF_BV`)**: Prove every MBA identity and opaque-constant generator equivalent to its original operation in Z3 bit-vector logic (`QF_BV`) across both 32-bit and 64-bit widths before integrating it into `src/mba_pass.cpp`.
2. **Differential execution testing**: Run an automated test suite comparing `none` vs. `mba-linear` / `mba-opaque` / `mba-poly` / `mba-combined` binaries on:
   - Boundary inputs (`0`, `1`, `-1` / `UINT32_MAX`, `INT32_MAX`, `INT32_MIN`, and 64-bit equivalents), and
   - Seeded random inputs.
   Require 100% output equality across all configurations before running any `angr` benchmark.
- **Current Empirical Status**: Implemented in [`tests/verify_mba_z3.py`](../tests/verify_mba_z3.py) (`unsat` across all 6 32/64-bit `QF_BV` checks) and [`tests/test_correctness.c`](../tests/test_correctness.c) (identical checksums across all 5 configurations in [07-mba-opaque-pass.md](07-mba-opaque-pass.md)).

---

## Risk 3: Measurement Hygiene in the `angr` Harness

### Problem
1. **Cross-run state bleed**: Evaluating multiple `(challenge, config)` pairs inside a single Python process allows `claripy` solver caches, VEX lift caches, and allocator state to carry over between runs, distorting both memory and timing measurements.
2. **Timing jitter and bundled cost**: Single-run `time.perf_counter()` measurements around `simgr.step()` are sensitive to OS scheduling and Z3 search heuristics. Additionally, `step_duration` bundles VEX IR lifting, `claripy` AST construction/simplification, and Z3 constraint solving into one number.

### Mitigation & Empirical Checks
- **Process isolation**: Execute each `(challenge, config)` run in a fresh Python subprocess with a fixed wall-clock timeout and explicitly logged solver/timeout parameters.
- **Pilot variance check & repeated trials**: Measure variance across repeated runs on a pilot challenge before fixing the final trial count for the full corpus run.
- **Honest metric scoping**: Report `step_duration` as end-to-end symbolic step latency (VEX lift + `claripy` + Z3), without claiming it isolates raw Z3 solver time unless per-query instrumentation (Stretch scope) is added and validated.
- **Memory & IRSB-split coverage**: Record subprocess peak RSS (`resource.getrusage(RUSAGE_CHILDREN).ru_maxrss` or `/proc/<pid>/status` `VmHWM`) and total solve/timeout wall-clock time alongside per-step `step_duration`, since MBA code bloat can cause VEX to split basic blocks into multiple IRSBs and change total step counts.

---

## Risk 4: Unfalsifiable "Human-Solvability Proxy" Claim

### Problem
Claiming that obfuscated binaries remain "human-solvable" based on unvalidated static complexity proxies is not defensible without a controlled user study; the `<30 min` baseline solvability target applies only to unobfuscated challenges before transformation.

### Mitigation (Claim A / Claim B Split)
- **Claim A (Measured, Core)**: Measure IR CFG preservation (`bb_count` and exact `cfg_edges` invariance as an automated pass/fail gate) and syntactic/algebraic code bloat (non-terminator `ir_insns` delta, `add32_64` count, `.text` bytes, and machine instruction count), reported both module-wide and isolated to `check()`. Do not extrapolate these metrics to decompiler effort (Ghidra/Hex-Rays) or overall human reverse-engineering difficulty.
- **Claim B (Out of Scope, Limitations)**: Explicitly declare actual human-solvability of obfuscated variants unmeasured and document it under Limitations.

### Current Empirical Status
- Automated IR metric extraction and CFG invariance gating are implemented in [`scripts/ir_metrics.py`](../scripts/ir_metrics.py) and [`scripts/build_pipeline.sh`](../scripts/build_pipeline.sh) and verified in [08-build-verify-pipeline.md](08-build-verify-pipeline.md).
