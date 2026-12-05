# Report 09 — Challenge Corpus Design, Calibration, & Verification

## Metadata
- **Schedule Row**: Challenge corpus (7 challenges: A1–E1, 32/64-bit, calibration & differential tests) (Core, Week 2–3)
- **Status**: Done
- **Produced / Referenced Artifacts**:
  - Shared challenge macros & staged mixers: [`corpus/common.h`](../corpus/common.h)
  - 7 challenge C sources (no embedded secret inputs):
    - [`corpus/a1_arx32.c`](../corpus/a1_arx32.c), [`corpus/a2_arx64.c`](../corpus/a2_arx64.c)
    - [`corpus/b1_staged32.c`](../corpus/b1_staged32.c), [`corpus/b2_staged64.c`](../corpus/b2_staged64.c)
    - [`corpus/c1_feistel64.c`](../corpus/c1_feistel64.c), [`corpus/d1_ctrl32.c`](../corpus/d1_ctrl32.c), [`corpus/e1_sum32.c`](../corpus/e1_sum32.c)
  - Keygen & native differential tester: [`scripts/keygen_helper.py`](../scripts/keygen_helper.py)
  - Calibration probe script: [`scripts/calibrate_challenge.py`](../scripts/calibrate_challenge.py)
  - `angr` fork-step gate script: [`scripts/gate_a1_fork.py`](../scripts/gate_a1_fork.py)
  - Pipeline builder & IR metrics: [`scripts/build_pipeline.sh`](../scripts/build_pipeline.sh), [`scripts/ir_metrics.py`](../scripts/ir_metrics.py)
- **Environment Additions**:
  - `angr==10.0.8`, `pyvex==10.0.8`, `z3-solver==5.4.1.0` (`z3 5.4.1`) in `.venv` (via `uv add angr`; in `angr 10.0.8`, `claripy` is exposed as `angr.claripy`).
  - `LLVM 18.1.3` (`clang-18`, `opt-18`, `llc-18`) unchanged from [06-optnone-fold-away.md](06-optnone-fold-away.md).

## Clues
- From [08-build-verify-pipeline.md](08-build-verify-pipeline.md) and [methodology-risks.md](methodology-risks.md), all challenges must compile uniformly through the 4-step pipeline (`clang-18 -O1 -Xclang -disable-llvm-passes` → `opt-18 -passes="default<O2>"` → `opt-18 -passes="<mode>"` → `llc-18 -O2 -relocation-model=pic`), enforce exact IR CFG invariance (`bb_count`, `cfg_edges`), and pass native differential testing across all 5 modes (`35` binaries total).
- Empirical pre-check of `default<O2>` showed `SimplifyCFG` flattens `if (...) return 1; return 0;` into branchless `zext i1 ... to i32`, which would push solver calls outside `simgr.step()`. [`corpus/common.h`](../corpus/common.h) uses `RET_IF(cond)` writing `static volatile int g_sink = 1` to preserve real `br i1` forks.
- To isolate `step_duration` cleanly under a `T = 180s` run cap, each challenge requires a calibrated `ROUNDS` baseline (`none`) near `0.5–2.0s` (with `a1_arx32` verified first via the fork-step gate).

## Actions Taken
1. Implemented [`corpus/common.h`](../corpus/common.h), all 7 challenge sources in `corpus/`, [`scripts/keygen_helper.py`](../scripts/keygen_helper.py), [`scripts/calibrate_challenge.py`](../scripts/calibrate_challenge.py), and [`scripts/gate_a1_fork.py`](../scripts/gate_a1_fork.py), plus `--cflags` support in [`scripts/build_pipeline.sh`](../scripts/build_pipeline.sh).
2. Installed `angr` into `.venv` (`uv add angr`) and ran the A1 fork-step gate on `a1_arx32.none`:
   ```bash
   .venv/bin/python scripts/gate_a1_fork.py /tmp/corpus_build/a1_arx32/a1_arx32.none --input-len 16 --verify-native
   ```
   and inspected `objdump -d -M intel --disassemble=check` + `.opt.ll` to verify branch behavior.
3. Probed `ROUNDS` per challenge with [`scripts/calibrate_challenge.py`](../scripts/calibrate_challenge.py) (`--timeout 15` / `20`), adjusted `a2_arx64.c` from 2 coupled `add64`/round to 1 `add64`/round (`na = a + b; nb = ROTL64(b ^ na, 13); a = nb; b = na;`) for finer solver granularity, and locked calibrated `ROUNDS` and `-DKEYGEN` constants into each `corpus/*.c`.
4. Built all `35` locked binaries, verified CFG invariance + `5/5` distinct disassemblies + `35/35` native differential tests, and verified all 7 locked `none` baselines in `angr`:
   ```bash
   for src in corpus/*.c; do
     stem="$(basename "${src%.c}")"
     ./scripts/build_pipeline.sh "$src" "/tmp/corpus_verify/$stem" --verify-fn check
   done
   python3 scripts/keygen_helper.py diff-test /tmp/corpus_verify
   # Followed by gate_a1_fork.py --verify-native --timeout 30 on each <stem>.none
   ```

## Results & Conclusions

1. **A1 Fork-Step Gate Passed (`ROUNDS=4` → `2` → `3`), revealing short-circuit branch lowering.**
   - On `a1_arx32.none` (`ROUNDS=4`), `simgr.step()` traced `steps=9`, `loop_total=85.6240s`, `eval_dt=13.0977s`, recovering exact secret `13579bdf2468ace0fedcba9876543210` (`native_rc=0`).
   - Per-step latency stayed `0.0025s–0.0043s` through the ARX loop (steps 1–4), then spiked directly inside `step()` at steps 5–8 (`0.3041s`, `2.6226s`, `22.3844s`, **`60.2948s`**), returning `5` states (`4` early-exit + `1` winning state).
   - Disassembly (`objdump -d`) showed why: although `a1_arx32.opt.ll` merges `((a^K0)|(b^K1)|(c^K2)|(d^K3)) == 0` into one `br i1`, `llc-18 -O2` expands the 4-way `and i1` into 4 sequential `cmp + jne` machine branches, causing incremental 1-, 2-, 3-, and 4-word Z3 checks inside `simgr.step()`.
   - Probe across rounds on `a1_arx32.none`: `ROUNDS=2` took `0.2767s`, `ROUNDS=3` took `3.2400s`, `ROUNDS=4` took `85.6240s` — confirming `ROUNDS=3` as the tightest fit near the calibration window without sacrificing `T=180s` headroom (`~53×`).

2. **Calibration Probe Findings & `a2_arx64` Granularity Adjustment.**
   - Initial 2-`add64`/round `a2_arx64` jumped from `0.0705s` (`ROUNDS=1`) to `>69s` timeout (`ROUNDS=2`). Switching `a2_arx64` to 1 `add64`/round yielded `0.0835s` (`ROUNDS=2`) and **`0.6152s`** (`ROUNDS=3`).
   - Probe observations on remaining challenges:
     - `b1_staged32`: `R=4` (`0.1026s`), `R=8` (`0.1599s`), `R=12` (`0.2170s`), `R=32` (`0.5238s`), **`R=64` (`0.9905s`)** — scales near-linearly with VEX step count because concrete early-exit checks resolve each stage independently.
     - `b2_staged64`: `R=2` (`0.1315s`), `R=4` (`0.1632s`), `R=16` (`0.4711s`), **`R=32` (`0.9149s`)**, `R=48` (`1.3534s`).
     - `c1_feistel64`: **`R=4` (`0.5246s`)**, `R=5` (`6.6814s`), `R=6` (`>15s`).
     - `d1_ctrl32`: `R=3` (`0.0854s`), `R=16` (`0.3880s`) — pure `GF(2)`-linear mixing stays sub-second even at 16 rounds; locked at `ROUNDS=3` to match `a1_arx32` as a clean round-count control.
     - `e1_sum32`: `R=2` (`0.0599s`), `R=3` (`0.0857s`), **`R=4` (`7.0576s`)** — retained at `ROUNDS=4` (`~26×` headroom below `T=180s`).

3. **Locked Corpus Baseline Verification (`none` across all 7 challenges).**

   | ID | Source | Bytes | Locked `ROUNDS` | `loop_total` (s) | `max_step` (s) | `eval_dt` (s) | Steps | Returned | Native Verify |
   | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
   | `A1` | [`corpus/a1_arx32.c`](../corpus/a1_arx32.c) | 16 | 3 | 3.4054 | 3.0630 (step 6) | 0.1109 | 8 | 5 | `rc=0` |
   | `A2` | [`corpus/a2_arx64.c`](../corpus/a2_arx64.c) | 16 | 3 | 0.6112 | 0.5461 (step 5) | 1.0001 | 6 | 3 | `rc=0` |
   | `B1` | [`corpus/b1_staged32.c`](../corpus/b1_staged32.c) | 12 | 64 | 0.9139 | 0.2413 (step 195) | 0.1310 | 196 | 4 | `rc=0` |
   | `B2` | [`corpus/b2_staged64.c`](../corpus/b2_staged64.c) | 32 | 32 | 0.9386 | 0.2557 (step 132) | 0.1040 | 133 | 5 | `rc=0` |
   | `C1` | [`corpus/c1_feistel64.c`](../corpus/c1_feistel64.c) | 8 | 4 | 0.4824 | 0.3655 (step 6) | 0.2096 | 7 | 3 | `rc=0` |
   | `D1` | [`corpus/d1_ctrl32.c`](../corpus/d1_ctrl32.c) | 16 | 3 | 0.0852 | 0.0209 (step 4) | 0.0080 | 8 | 5 | `rc=0` |
   | `E1` | [`corpus/e1_sum32.c`](../corpus/e1_sum32.c) | 16 | 4 | 6.7691 | 6.7541 (step 5) | 5.9122 | 6 | 2 | `rc=0` |

4. **Full 35-Binary Pipeline & Differential Verification (`7 challenges × 5 modes`).**

   | ID | `check()` BBs | `check()` Edges | `check()` `add32_64` | `check()` IR Insns (`none` → `mba-combined`) | `check()` Asm Insns (`none` → `mba-combined`) | Survival | Diff Test |
   | --- | ---: | ---: | ---: | --- | --- | --- | --- |
   | `A1` | 5 | 6 | 4 | 31 → 122 (`+91`) | 30 → 122 | 5/5 distinct | 5/5 pass |
   | `A2` | 5 | 6 | 2 | 16 → 61 (`+45`) | 25 → 93 | 5/5 distinct | 5/5 pass |
   | `B1` | 9 | 14 | 6 | 34 → 166 (`+132`) | 46 → 179 | 5/5 distinct | 5/5 pass |
   | `B2` | 11 | 18 | 8 | 45 → 221 (`+176`) | 68 → 305 | 5/5 distinct | 5/5 pass |
   | `C1` | 5 | 6 | 2 | 19 → 64 (`+45`) | 24 → 97 | 5/5 distinct | 5/5 pass |
   | `D1` | 5 | 6 | 2 | 32 → 77 (`+45`) | 34 → 81 | 5/5 distinct | 5/5 pass |
   | `E1` | 5 | 6 | 6 | 26 → 163 (`+137`) | 23 → 159 | 5/5 distinct | 5/5 pass |

   - Exact IR CFG invariance (`bb_count` and `cfg_edges` for both `module` and `check`) passed across all `35` builds, every challenge produced `5/5` unique `check()` disassembly hashes, and all `35` binaries passed `diff-test` (`valid` → `0`, two invalid inputs → `1`, short read → `2`).

## Caveats / Handoff
- **OS-level timeout required in Row 11 harness**: During calibration (`a2_arx64` at `R=2`), a single `simgr.step()` call blocked inside Z3 past Python's between-step `elapsed >= timeout` check. Row 11's isolated-subprocess runner must enforce the `T = 180s` cap at the OS subprocess boundary (`subprocess.run(..., timeout=180)` or process-group kill), not only inside the `step()` loop.
- **Unicorn warning**: `angr 10.0.8` logs an error loading `unicornlib.so` and disables Unicorn; symbolic execution via `simgr.step()` does not require Unicorn and runs cleanly.
- **Control & non-bijective interpretation**: `D1` (`0.0852s`) isolates MBA on 1 symbolic `add` (+1 concrete loop-counter `add`) with `GF(2)`-linear mixing; `E1` (`6.7691s`, non-bijective sum invariant) is an external-validity probe to be reported separately from `A1–C1`.
- **Ready for Row 10**: Wrap [`scripts/build_pipeline.sh`](../scripts/build_pipeline.sh) across all 7 `corpus/*.c` files to materialize the 35-binary artifact set and collect aggregated Claim A IR/size metrics plus native runtime overhead.
