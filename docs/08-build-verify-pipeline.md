# Report 08 — Build & Verify Pipeline (`.ll` Diff, CFG Invariance, & `objdump`)

## Metadata
- **Schedule Row**: Build/verify pipeline + dump `.ll` diff + `objdump` confirm MBA survival in binary (Core, Week 2)
- **Status**: Done
- **Produced / Referenced Artifacts**:
  - Reusable pipeline & verification script: [`scripts/build_pipeline.sh`](../scripts/build_pipeline.sh) (replaces stale `pass.sh`)
  - Exact LLVM IR metrics parser: [`scripts/ir_metrics.py`](../scripts/ir_metrics.py)
  - Constant-operand & ARX loop smoke test: [`tests/test_pipeline_arx.c`](../tests/test_pipeline_arx.c)
  - Regression test suite: [`tests/test_correctness.c`](../tests/test_correctness.c)
  - Pass plugin source: [`src/mba_pass.cpp`](../src/mba_pass.cpp)

## Clues
- From [07-mba-opaque-pass.md](07-mba-opaque-pass.md), the 4-step pipeline (`default<O2>` before `mba-*` → `llc-18 -O2 -relocation-model=pic` → `clang-18`) proved correct and distinct on isolated register-register `add32`/`add64` functions, but was executed via ad-hoc `/tmp/` loops while `pass.sh` remained stale.
- Two IR/codegen cases common in real challenges had not yet been verified through the pipeline:
  1. **Constant-operand `add`** (`x + C`), where `DAGCombiner` has more opportunity to fold constants during `llc-18 -O2`.
  2. **Multi-BB / looped ARX functions with `phi` nodes**, where we must confirm **0 new basic blocks and 0 new branches** are introduced (the core hypothesis invariant).

## Actions Taken
1. Replaced stale `pass.sh` with [`scripts/build_pipeline.sh`](../scripts/build_pipeline.sh), automating:
   - Shared `-O1 -Xclang -disable-llvm-passes` → `default<O2>` baseline IR generation.
   - Per-mode pass execution (`mba-linear`, `mba-opaque`, `mba-poly`, `mba-combined`), `.ll.diff` generation (`diff -u`), and IR CFG invariance checking (basic-block count and `br`/`switch` terminator count vs. baseline).
   - `llc-18 -O2 -relocation-model=pic` lowering, PIE linking, `.text` section sizing (`objdump -h`), per-function `objdump -d -M intel` SHA-256 distinctness checks (`--verify-fn`), and runtime output diffing against `none` (`--run-check`).
2. Added [`tests/test_pipeline_arx.c`](../tests/test_pipeline_arx.c) containing 32-bit and 64-bit constant-operand additions (`add_const32`, `add_const64`) and multi-round ARX loops (`arx_mix32`, `arx_mix64`).
3. Executed the pipeline verification against both test suites:
   ```bash
   ./scripts/build_pipeline.sh tests/test_pipeline_arx.c /tmp/pipe_arx \
     --verify-fn add_const32,add_const64,arx_mix32,arx_mix64 --run-check

   ./scripts/build_pipeline.sh tests/test_correctness.c /tmp/pipe_corr \
     --verify-fn add32,add64 --run-check
   ```

## Results & Conclusions

1. **Strict CFG invariance across loops and multi-BB functions.**
   - On `test_pipeline_arx.c`, all 5 modes (`none`, `mba-linear`, `mba-opaque`, `mba-poly`, `mba-combined`) reported identical IR CFG counts: **`bbs=16`, `br_switch=11`** (`0` new basic blocks, `0` new branches).
   - On `test_correctness.c`, all 5 modes reported identical IR CFG counts: **`bbs=10`, `br_switch=5`**.
   - In `test_pipeline_arx.c`, `MbaPass` transformed `1` add in `add_const32`, `1` in `add_const64`, `5` in `arx_mix32`, `7` in `arx_mix64`, and `16` in `main`, producing non-empty `.ll.diff` patches (`+198/-108` lines for `mba-linear`, `+448/-103` for `mba-opaque`, `+438/-108` for `mba-poly`, `+783/-108` for `mba-combined`).

2. **Constant-operand `add` and ARX loops survive `llc-18 -O2 -relocation-model=pic` with 5/5 distinct disassemblies.**

   | Function | `none` (insns / sha) | `mba-linear` | `mba-opaque` | `mba-poly` | `mba-combined` |
   | --- | --- | --- | --- | --- | --- |
   | `add_const32` | `2` / `9a15b95a2d1e` | `5` / `cd7f235ba58e` | `15` / `4348eac01db3` | `13` / `9e114bafb757` | `24` / `dbcea0dc0a91` |
   | `add_const64` | `4` / `cfc87945c48a` | `7` / `392e29a088ef` | `19` / `3c37c2e3f9de` | `27` / `a943c4a39e08` | `40` / `36a7794d20fa` |
   | `arx_mix32` | `26` / `9cfc959fbba8` | `41` / `842ab6e1479c` | `98` / `00476201e052` | `81` / `ed17de02ee2d` | `141` / `962f80168ca8` |
   | `arx_mix64` | `29` / `32757f23e297` | `53` / `be4c26237e95` | `118` / `ec9878b0a25b` | `153` / `9c495ddf38ef` | `232` / `47a1e102bd2e` |

   - Object `.text` size on `test_pipeline_arx.o`: `none = 616 B`, `mba-linear = 917 B` (`1.49x`), `mba-opaque = 1891 B` (`3.07x`), `mba-poly = 2575 B` (`4.18x`), `mba-combined = 3833 B` (`6.22x`).
   - Inspection of `add_const32` disassembly (`x + 0x9E3779B9u`) shows expected minor `DAGCombiner` constant canonicalizations without collapsing any mode:
     - `mba-linear` / `mba-poly` mask out bit 31 in `(x & 0x9e3779b9) * 2` (`and edi, 0x1e3779b9; lea eax, [rax+rdi*2]`).
     - `mba-opaque` precomputes `~0x9e3779b9 = 0x61c88646` and folds `0x9e3779b9 + 1` into `add eax, 0x9e3779ba` while retaining all minterm operations (`15` insns vs. `2` in `none`).
     - `mba-combined` folds $Z$'s `+1` into `a0` (`0x5eed1235`) while retaining both polynomial Horner stages and the opaque-zero terms (`24` insns).

3. **Runtime equivalence confirmed on both suites.**
   - `test_pipeline_arx.c` produced identical stdout (`arx32=0xaf28cd7720583d4c`, `arx64=0x88720228567d9ebc`) across all 5 modes (`[PASS - Correctness]`).
   - `test_correctness.c` regression run via `build_pipeline.sh` likewise passed CFG invariance (`bbs=10`, `br_switch=5`), 5/5 distinct `add32`/`add64` disassemblies, and `--run-check`.

4. **Post-Review Patch: Exact CFG Edge Classification & Per-Function IR Metrics.**
   - Replaced coarse `awk` `br`/`switch` line counting in [`scripts/build_pipeline.sh`](../scripts/build_pipeline.sh) with [`scripts/ir_metrics.py`](../scripts/ir_metrics.py), classifying terminators into exact outgoing edges (`br label` = 1, `br i1` = 2, `switch` = 1 + cases, `invoke` = 2, `ret`/`unreachable` = 0), counting non-terminator `ir_insns` and `i32`/`i64` `add` counts both module-wide and per `--verify-fn` function, and writing `<stem>.metrics.csv`.
   - Verified exact CFG invariance across all 5 modes on both suites:
     - `test_pipeline_arx.c`: `module` (`bbs=16, edges=17`), `add_const32` (`1, 0`), `add_const64` (`1, 0`), `arx_mix32` (`4, 5`), `arx_mix64` (`5, 6`).
     - `test_correctness.c`: `module` (`bbs=10, edges=8`), `add32` (`1, 0`), `add64` (`1, 0`).
   - Non-terminator IR instruction bloat (`ir_insns` / `delta`) on `test_pipeline_arx.c`:
     - `module`: `116 (+0)` → `206 (+90)` (`mba-linear`) / `461 (+345)` (`mba-opaque`) / `446 (+330)` (`mba-poly`) / `791 (+675)` (`mba-combined`).
     - `arx_mix32`: `21 (+0)` → `36 (+15)` / `79 (+58)` / `76 (+55)` / `134 (+113)`.
     - `arx_mix64`: `25 (+0)` → `46 (+21)` / `105 (+80)` / `102 (+77)` / `182 (+157)`.
   - Validated `ir_metrics.py` against an explicit-entry + 3-case `switch` + `br i1` + `br label` IR snippet (`ir_insns=3, bbs=6, edges=8`).

## Caveats / Handoff
- **IR-level CFG check vs. machine CFG**: `build_pipeline.sh` verifies basic-block and `br`/`switch` counts at the LLVM IR level (`*.ll`). It does not separately count x86-64 conditional jumps in `objdump` (though `MbaPass` inserts no `cmp`, `select`, or `br`).
- **Ready for Row 09 & Row 10**: Define the human-solvability proxy before building the 5–8 challenge corpus (Row 09), then wrap [`scripts/build_pipeline.sh`](../scripts/build_pipeline.sh) in Row 10 to automate corpus-wide builds and binary size/runtime overhead collection.
