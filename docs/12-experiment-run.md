# Report 12 — Full Corpus × Configuration `angr` Experiment Run

## Metadata
- **Schedule Row**: Corpus × configuration execution & raw data (Core, Week 3)
- **Status**: Done
- **Produced / Referenced Artifacts**:
  - Raw summary dataset (70 runs): [`results/angr_runs.csv`](../results/angr_runs.csv)
  - Per-step JSONL traces & summaries (70 runs): `results/steps/<stem>.<mode>.rep<1|2>.jsonl` (and `.summary.json`)
  - Harness & worker scripts: [`scripts/run_angr_harness.py`](../scripts/run_angr_harness.py), [`scripts/angr_worker.py`](../scripts/angr_worker.py)
- **Environment**:
  - Identical to [11-angr-harness.md](11-angr-harness.md) (`angr==10.0.8`, `pyvex==10.0.8`, `z3-solver==5.4.1.0`, binaries from [10-config-overhead.md](10-config-overhead.md)).

## Clues
- From [10-config-overhead.md](10-config-overhead.md), all 35 corpus binaries (`7 challenges × 5 modes`) are compiled identically via `default<O2>` → `<mode>` → `llc-18 -O2 -relocation-model=pic`, satisfy exact IR CFG invariance, and pass native differential tests.
- From [11-angr-harness.md](11-angr-harness.md), each `(challenge, mode, rep)` executes in an isolated subprocess with `T = 180s` solve budget (parent backup `SIGKILL` at `182.5s`), recording `step_duration_s`, state counts, subprocess peak RSS, and native verification of recovered inputs.

## Actions Taken
1. Verified all 35 binaries present in `build/corpus/`.
2. Executed the full 70-run matrix (`7 challenges × 5 modes × 2 reps`) sequentially:
   ```bash
   .venv/bin/python scripts/run_angr_harness.py \
     --build-root build/corpus \
     --out-csv results/angr_runs.csv \
     --steps-dir results/steps \
     --reps 2 \
     --timeout 180
   ```
   Total batch wall-clock duration: **1h 0m 35s**.
3. Validated raw completeness (`70` CSV rows, `70` `.jsonl` trace files, `0` duplicates, `0` errors, `0` invalid solutions).

## Results & Conclusions

1. **Data Integrity & Checkpoint 2 Readiness.**
   - **`70/70` runs completed cleanly**: `56/70` solved (`100%` passed `native_verified == True`), `14/70` timed out (`>= 180s`, censored and retained without omission), `0` `error` runs, `0` `invalid_solution` runs.
   - **Invariant step & state counts**: Across every solved run (`56/56`), `steps_completed`, `max_active` (`2`), `final_returned` (`5`/`3`/`4`/`5`/`3`/`5`/`2`), `final_deadended` (`0`), and `final_errored` (`0`) stayed **100% identical** across all 5 configurations — zero path explosion and zero VEX IRSB step-count drift.

2. **Mode-Level Timeout Rate & Peak RSS Summary (`14` runs per mode).**

   | Mode | Solved | Timed Out (`>= 180s`) | Median Peak RSS (MiB) | Max Peak RSS (MiB) |
   | --- | ---: | ---: | ---: | ---: |
   | `none` | 14 / 14 | 0 / 14 (0%) | 182.8 | 197.1 |
   | `mba-linear` | 14 / 14 | 0 / 14 (0%) | 182.0 | 272.7 |
   | `mba-opaque` | 8 / 14 | 6 / 14 (43%) | 253.9 | 537.3 |
   | `mba-poly` | 14 / 14 | 0 / 14 (0%) | 182.2 | 264.4 |
   | `mba-combined` | 6 / 14 | 8 / 14 (57%) | 470.2 | 1140.7 |

3. **Full `7 × 5` Cell Summary (Rep 1 / Rep 2; timeouts logged as censored `>= 180s`).**

   | Challenge | Mode | Solved | `loop_total` (s, rep1 / rep2) | `max_step` (s, rep1 / rep2) | `eval_dt` (s) | Steps | `max_act` / `ret` | Peak RSS (MiB) |
   | --- | --- | --- | --- | --- | --- | ---: | --- | ---: |
   | `a1_arx32` | `none` | 2/2 | 3.061 / 3.186 | 2.732 / 2.860 | 0.104 / 0.104 | 8 | 2 / 5 | 182.7 |
   | `a1_arx32` | `mba-linear` | 2/2 | 1.005 / 0.987 | 0.291 / 0.297 | 0.115 / 0.121 | 8 | 2 / 5 | 184.8 |
   | `a1_arx32` | `mba-opaque` | 0/2 | `>=180` / `>=180` | 174.847 / 174.622 | — | 6 | 2 / 2 | 253.9 |
   | `a1_arx32` | `mba-poly` | 2/2 | 1.020 / 0.938 | 0.313 / 0.298 | 0.161 / 0.155 | 8 | 2 / 5 | 185.4 |
   | `a1_arx32` | `mba-combined` | 0/2 | `>=180` / `>=180` | 125.367 / 120.577 | — | 8 | 2 / 1 | 470.2 |
   | `a2_arx64` | `none` | 2/2 | 0.629 / 0.636 | 0.556 / 0.566 | 1.036 / 1.034 | 6 | 2 / 3 | 182.7 |
   | `a2_arx64` | `mba-linear` | 2/2 | 0.100 / 0.110 | 0.048 / 0.053 | 0.025 / 0.027 | 6 | 2 / 3 | 182.0 |
   | `a2_arx64` | `mba-opaque` | 0/2 | `>=180` / `>=180` | 4.985 / 6.005 | — | 4 | 2 / 0 | 232.4 |
   | `a2_arx64` | `mba-poly` | 2/2 | 0.130 / 0.139 | 0.059 / 0.060 | 0.027 / 0.022 | 6 | 2 / 3 | 182.2 |
   | `a2_arx64` | `mba-combined` | 2/2 | 62.437 / 83.861 | 53.434 / 71.429 | 8.766 / 8.814 | 6 | 2 / 3 | 439.6 |
   | `b1_staged32` | `none` | 2/2 | 0.994 / 0.941 | 0.245 / 0.244 | 0.124 / 0.136 | 196 | 2 / 4 | 196.8 |
   | `b1_staged32` | `mba-linear` | 2/2 | 49.100 / 53.676 | 22.672 / 24.929 | 8.170 / 8.232 | 196 | 2 / 4 | 272.7 |
   | `b1_staged32` | `mba-opaque` | 2/2 | 67.688 / 67.613 | 36.655 / 36.421 | 36.360 / 29.800 | 196 | 2 / 4 | 536.8 |
   | `b1_staged32` | `mba-poly` | 2/2 | 55.739 / 54.897 | 28.666 / 28.433 | 8.903 / 8.849 | 196 | 2 / 4 | 264.3 |
   | `b1_staged32` | `mba-combined` | 0/2 | `>=180` / `>=180` | 0.007 / 0.008 | — | 64 | 1 / 0 | 1073.9 |
   | `b2_staged64` | `none` | 2/2 | 0.860 / 0.884 | 0.219 / 0.214 | 0.106 / 0.109 | 133 | 2 / 5 | 194.7 |
   | `b2_staged64` | `mba-linear` | 2/2 | 2.851 / 2.858 | 1.262 / 1.261 | 0.371 / 0.361 | 133 | 2 / 5 | 256.4 |
   | `b2_staged64` | `mba-opaque` | 2/2 | 90.048 / 90.024 | 43.308 / 42.870 | 8.727 / 8.658 | 133 | 2 / 5 | 489.0 |
   | `b2_staged64` | `mba-poly` | 2/2 | 2.505 / 2.495 | 0.916 / 0.901 | 0.293 / 0.285 | 133 | 2 / 5 | 246.9 |
   | `b2_staged64` | `mba-combined` | 0/2 | `>=180` / `>=180` | 0.009 / 0.007 | — | 32 | 1 / 0 | 1138.6 |
   | `c1_feistel64` | `none` | 2/2 | 0.568 / 0.504 | 0.418 / 0.377 | 0.240 / 0.210 | 7 | 2 / 3 | 181.2 |
   | `c1_feistel64` | `mba-linear` | 2/2 | 0.553 / 0.508 | 0.407 / 0.376 | 0.148 / 0.145 | 7 | 2 / 3 | 181.8 |
   | `c1_feistel64` | `mba-opaque` | 2/2 | 0.699 / 0.628 | 0.348 / 0.304 | 0.512 / 0.435 | 7 | 2 / 3 | 184.5 |
   | `c1_feistel64` | `mba-poly` | 2/2 | 0.466 / 0.439 | 0.322 / 0.303 | 0.173 / 0.164 | 7 | 2 / 3 | 181.9 |
   | `c1_feistel64` | `mba-combined` | 2/2 | 41.577 / 39.774 | 24.579 / 23.247 | 12.041 / 12.175 | 7 | 2 / 3 | 239.5 |
   | `d1_ctrl32` | `none` | 2/2 | 0.085 / 0.081 | 0.021 / 0.020 | 0.009 / 0.008 | 8 | 2 / 5 | 180.7 |
   | `d1_ctrl32` | `mba-linear` | 2/2 | 0.096 / 0.097 | 0.030 / 0.031 | 0.033 / 0.033 | 8 | 2 / 5 | 181.0 |
   | `d1_ctrl32` | `mba-opaque` | 2/2 | 0.151 / 0.150 | 0.082 / 0.084 | 0.089 / 0.089 | 8 | 2 / 5 | 180.6 |
   | `d1_ctrl32` | `mba-poly` | 2/2 | 0.095 / 0.104 | 0.029 / 0.030 | 0.026 / 0.027 | 8 | 2 / 5 | 180.8 |
   | `d1_ctrl32` | `mba-combined` | 2/2 | 0.441 / 0.444 | 0.372 / 0.373 | 0.457 / 0.495 | 8 | 2 / 5 | 190.2 |
   | `e1_sum32` | `none` | 2/2 | 7.737 / 7.061 | 7.719 / 7.044 | 6.457 / 6.207 | 6 | 2 / 2 | 189.2 |
   | `e1_sum32` | `mba-linear` | 2/2 | 0.382 / 0.390 | 0.367 / 0.373 | 0.203 / 0.198 | 6 | 2 / 2 | 179.8 |
   | `e1_sum32` | `mba-opaque` | 0/2 | `>=180` / `>=180` | 0.005 / 0.005 | — | 4 | 1 / 0 | 342.2 |
   | `e1_sum32` | `mba-poly` | 2/2 | 0.306 / 0.321 | 0.284 / 0.298 | 0.251 / 0.273 | 6 | 2 / 2 | 179.5 |
   | `e1_sum32` | `mba-combined` | 0/2 | `>=180` / `>=180` | 0.007 / 0.008 | — | 4 | 1 / 0 | 591.2 |

4. **Initial Signals Observed (for detailed analysis in Row 14):**
   - **Strong separation across configurations** (Checkpoint 2 gate passed): `mba-opaque` (`6/14` timeouts, up to `103×` slowdown on `b2_staged64`) and `mba-combined` (`8/14` timeouts, up to `116×` on `a2_arx64`, `76×` on `c1_feistel64`, peak RSS up to `1.14 GB`) dramatically dominate `mba-linear` and `mba-poly` (`0/14` timeouts).
   - **Falsified sub-hypothesis on `mba-poly` vs. `mba-linear`**: `mba-poly` (`f⁻¹(f(Linear))` without opaque zero) tracked `mba-linear` closely across all 7 challenges — and both solved *faster* than `none` on `a1_arx32` (~3×), `a2_arx64` (~5–6×), and `e1_sum32` (~20–24×), while slowing staged `b1_staged32` (~50–55×) and `b2_staged64` (~3×). Only when `Z(a,b)` is added inside `f⁻¹(f(Linear) + Z)` (`mba-combined`) or directly (`mba-opaque`) does Z3 bit-blasting stall.
   - **Control (`d1_ctrl32`) confirmation**: With 0 `add`s in mixing and 1 symbolic `add` at the final check, `d1_ctrl32` stayed sub-second across all 5 modes (`0.08s` → `0.44s`), confirming that multi-round `add` mixing (present in `A1–C1`, `E1`) drives the multi-order-of-magnitude solver blowup.

## Caveats / Handoff
- **Right-censored timeouts**: For `14/70` runs killed at `182.5s`, `loop_total_s` reflects the `180s + 2.5s` hard kill boundary and `max_step_s` only reflects *completed* steps prior to the stalled step; Row 14 must report timeouts via survival/censored framing (`>= 180s`) rather than averaging them with solved times.
- **Reproducibility across reps**: Across all 35 cells, `rep=1` and `rep=2` agreed tightly (identical solve/timeout outcomes in `35/35` cells; small variance on `a2_arx64 mba-combined` `62.4s` vs `83.9s`), so `reps=2` gives stable signal.
- **Next step**: Formalize **Checkpoint 2** (`docs/13-checkpoint-2.md`) and run cross-table/chart analysis (`docs/14-data-analysis.md`).
