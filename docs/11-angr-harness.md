# Report 11 — `angr` Symbolic Execution Measurement Harness

## Metadata
- **Schedule Row**: `angr` harness (state count, `step_duration`, subprocess peak RSS) (Core, Week 3)
- **Status**: Done
- **Produced / Referenced Artifacts**:
  - Isolated per-run worker: [`scripts/angr_worker.py`](../scripts/angr_worker.py)
  - Batch harness orchestrator (`--resume`, CSV + JSONL traces, native verify): [`scripts/run_angr_harness.py`](../scripts/run_angr_harness.py)
  - Target corpus binaries: `build/corpus/<stem>/<stem>.<mode>` (verified in [10-config-overhead.md](10-config-overhead.md))
- **Environment**:
  - `angr==10.0.8` (`angr.claripy`), `pyvex==10.0.8`, `z3-solver==5.4.1.0` (`z3 5.4.1`) in `.venv`.

## Clues
- From [methodology-risks.md](methodology-risks.md#risk-3-measurement-hygiene-in-the-angr-harness) and [09-challenge-corpus.md](09-challenge-corpus.md):
  1. Each `(challenge, mode, rep)` evaluation must execute in a **fresh isolated subprocess** to eliminate cross-run `claripy` solver-cache and VEX lift-cache bleed.
  2. `resource.getrusage(RUSAGE_CHILDREN).ru_maxrss` called in a parent orchestrator tracks the cumulative maximum across *all* exited children rather than each individual child; measuring `RUSAGE_SELF` inside the worker (with `/proc/<pid>/status` `VmHWM` fallback on hard kill) gives exact per-run peak RSS.
  3. During Row 09 calibration, a single `simgr.step()` call inside Z3 could block past Python loop-level checks, requiring an OS-enforced subprocess timeout alongside line-buffered per-step JSONL logging so timed-out runs preserve partial step metrics.

## Actions Taken
1. Implemented [`scripts/angr_worker.py`](../scripts/angr_worker.py):
   - Entrypoint `call_state(check_addr, buf_addr, ret_addr=0x41414140)` with symbolic `buf` (`claripy.BVS`), `g_sink` initialized to `0`, and `simgr.step()` timed via `time.perf_counter()`.
   - Line-buffered JSONL logging (`loop_start`, per-`step` `step_duration_s` + `active`/`returned`/`deadended`/`errored` counts + active PCs, `timeout`/`done`).
   - Worker-side `threading.Timer` watchdog + `RUSAGE_SELF` `ru_maxrss` capture.
2. Implemented [`scripts/run_angr_harness.py`](../scripts/run_angr_harness.py):
   - Spawns `angr_worker.py` in a fresh process group (`start_new_session=True`), enforces OS backup kill (`os.killpg(..., SIGKILL)`) at `timeout_s + 2.5s` while reading `/proc/<pid>/status` `VmHWM` immediately before killing.
   - Verifies every recovered `sol_hex` natively against the target binary (`returncode == 0`), flushes every CSV row incrementally, and supports `--resume`.
3. Executed pilot verification runs in `/tmp/harness_pilot` (solved runs, negative-effect check, `--resume`, and mid-Z3 timeout):
   ```bash
   .venv/bin/python scripts/run_angr_harness.py \
     --challenges d1_ctrl32 --modes none,mba-linear,mba-opaque,mba-poly,mba-combined \
     --reps 2 --timeout 30 --out-csv /tmp/harness_pilot/d1_pilot.csv --steps-dir /tmp/harness_pilot/steps

   .venv/bin/python scripts/run_angr_harness.py \
     --challenges a2_arx64 --modes none,mba-linear --reps 2 --timeout 30 \
     --out-csv /tmp/harness_pilot/a2_pilot.csv --steps-dir /tmp/harness_pilot/steps

   .venv/bin/python scripts/run_angr_harness.py \
     --challenges e1_sum32 --modes none --reps 1 --timeout 2.0 \
     --out-csv /tmp/harness_pilot/timeout_pilot.csv --steps-dir /tmp/harness_pilot/steps
   ```

## Results & Conclusions

1. **Pilot 1 (`d1_ctrl32`, 5 modes × 2 reps = 10 isolated runs): invariant state/step counts, verified solutions, distinct RSS.**

   | Mode | Rep 1 `loop_total` (s) | Rep 2 `loop_total` (s) | `max_step` (s) | Steps | `max_active` / `returned` | Peak RSS (KiB) | Native Verify |
   | --- | ---: | ---: | ---: | ---: | --- | ---: | --- |
   | `none` | 0.141 | 0.089 | 0.069 / 0.025 | 8 | 2 / 5 | 184,788 / 185,040 | `True` |
   | `mba-linear` | 0.095 | 0.105 | 0.030 / 0.031 | 8 | 2 / 5 | 185,248 / 185,088 | `True` |
   | `mba-opaque` | 0.150 | 0.153 | 0.078 / 0.078 | 8 | 2 / 5 | 185,264 / 185,380 | `True` |
   | `mba-poly` | 0.101 | 0.101 | 0.029 / 0.029 | 8 | 2 / 5 | 185,048 / 185,232 | `True` |
   | `mba-combined` | 0.449 | 0.490 | 0.372 / 0.408 | 8 | 2 / 5 | 195,064 / 194,716 | `True` |

   - All 10 runs executed in fresh PIDs, recovered the exact 16-byte secret (`native_verified=True`), and maintained identical `steps=8`, `max_active=2`, `final_returned=5`, `deadended=0`, `errored=0`.

2. **Pilot 2 (`a2_arx64`, `none` vs. `mba-linear`, 2 reps): empirical evidence of non-monotonic `mba-linear` effect.**
   - `a2_arx64 none`: `loop_total = 0.652s` (rep 1), `0.615s` (rep 2); `max_step = 0.575s / 0.543s`.
   - `a2_arx64 mba-linear`: `loop_total = 0.098s` (rep 1), `0.114s` (rep 2); `max_step = 0.047s / 0.054s` (**~6× faster** than `none`, `native_verified=True`).
   - This demonstrates early that linear MBA `(a^b) + 2*(a&b)` is not guaranteed to slow Z3 bit-blasting on every 64-bit ARX structure — reinforcing the need to run the full Row 12 matrix without prejudging outcomes.

3. **Pilot 3 (`e1_sum32 none`, `T = 2.0s` mid-Z3 timeout) & `--resume`: GIL behavior and OS kill verified.**
   - With `hard_timeout = timeout_s + 10.0` initially, the worker's Python `threading.Timer` did *not* interrupt Z3 mid-call (the worker finished step 5's Z3 query at `6.958s`, showing Z3 holds the Python GIL during `simgr.step()`).
   - After tightening `hard_timeout = timeout_s + 2.5s` in [`scripts/run_angr_harness.py`](../scripts/run_angr_harness.py), re-running `e1_sum32 none` at `T = 2.0s` triggered parent `os.killpg(..., SIGKILL)` cleanly at **`wall_total_s = 4.511s`**, recording `status=timeout`, `steps_completed=4` (all pre-hang steps preserved in the JSONL trace), `max_step_s=0.004657s`, and `/proc/<pid>/status` `VmHWM = 185,964 KiB`.
   - Re-running with `--resume` skipped the completed `(e1_sum32, none, 1)` entry without duplicating rows.

## Caveats / Handoff
- **`hard_timeout` margin**: Parent `SIGKILL` runs at `timeout_s + 2.5s` (covering Python + `angr` startup/load latency of `~1.5s`, verified on `d1_ctrl32` where `wall_total_s - loop_total_s` was `~1.5–2.2s`). For `T = 180s` in Row 12, any run hanging mid-Z3 will be terminated cleanly at `<= 182.5s` with `VmHWM` and all completed JSONL steps preserved.
- **`eval_dt_s` scope**: `loop_total_s` measures the `simgr.step()` loop; `eval_dt_s` measures concrete model extraction after `RET_ADDR` is reached. Both are recorded separately in `results/angr_runs.csv`.
- **Ready for Row 12**: Run `.venv/bin/python scripts/run_angr_harness.py --reps 2 --timeout 180` across all `7 × 5 × 2 = 70` runs to populate `results/angr_runs.csv` and `results/steps/`.
