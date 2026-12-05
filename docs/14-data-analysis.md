# Report 14 — Cross-Configuration Data Analysis & Hypothesis Evaluation

## Metadata
- **Schedule Row**: Data analysis (tables & charts) (Core, Week 4)
- **Status**: Done
- **Produced / Referenced Artifacts**:
  - Analysis & plotting script: [`scripts/analyze_results.py`](../scripts/analyze_results.py)
  - Merged 35-cell summary table: [`results/summary_table.csv`](../results/summary_table.csv)
  - Input datasets: [`results/claim_a_metrics.csv`](../results/claim_a_metrics.csv), [`results/runtime_overhead.csv`](../results/runtime_overhead.csv), [`results/angr_runs.csv`](../results/angr_runs.csv), `results/steps/*.jsonl`
  - Figures:
    - [`results/figures/fig1_angr_solve_time.png`](../results/figures/fig1_angr_solve_time.png)
    - [`results/figures/fig2_timeout_and_rss.png`](../results/figures/fig2_timeout_and_rss.png)
    - [`results/figures/fig3_overhead_pareto.png`](../results/figures/fig3_overhead_pareto.png)
    - [`results/figures/fig4_step_latency_profile.png`](../results/figures/fig4_step_latency_profile.png)
- **Environment**:
  - Added `matplotlib==3.11.2` (`numpy==2.5.5`, `pillow==13.0.0`) to `.venv`; analysis uses the exact artifacts from [10-config-overhead.md](10-config-overhead.md) and [12-experiment-run.md](12-experiment-run.md).

## Clues
- From [10-config-overhead.md](10-config-overhead.md), all 35 builds satisfy `bb_delta == 0` and `cfg_edges_delta == 0`, with `check()` machine-code byte growth of `1.20×–1.85×` (`mba-linear`), `1.78×–4.79×` (`mba-opaque`), `2.02×–5.91×` (`mba-poly`), and `2.70×–9.05×` (`mba-combined`), and native runtime overhead of `1.28×–16.37×`.
- From [12-experiment-run.md](12-experiment-run.md), `70/70` `angr` runs completed (`56` solved with `native_verified=True`, `14` right-censored timeouts `>=180s`, `0` errors), with identical `steps_completed`, `max_active`, and `final_returned` across all 5 modes on every solved challenge.

## Actions Taken
1. Installed `matplotlib` into `.venv` (`uv add matplotlib`).
2. Wrote and ran [`scripts/analyze_results.py`](../scripts/analyze_results.py) to join Claim A (`check()` scope), native runtime overhead, `angr` run summaries, and per-step `.jsonl` traces into [`results/summary_table.csv`](../results/summary_table.csv), generate 4 300-DPI figures in `results/figures/`, and verify the Z3 `som=True` polynomial normalization behavior:
   ```bash
   .venv/bin/python scripts/analyze_results.py
   ```
3. Visually inspected all 4 rendered PNGs for legibility, adjusted legend placement (`fig1`) and scatter label offsets (`fig3`), and re-ran.

## Results & Conclusions

### 1. Integrated Cost vs. Resistance Matrix (`35` Cells)
All `angr` slowdown factors below divide mean `loop_total_s` by `none`'s mean `loop_total_s`; censored cells (`0/2` solved at `T = 180s`) report strict lower bounds (`>= 180 / none_mean`). `D1` (0-add mixing control) and `E1` (non-bijective sum probe) are separated from the main bijective corpus (`A1–C1`).

| Group | Challenge | Mode | `check()` Bytes (×) | Native ns (×) | `angr` Solve (s) | `angr` Slowdown | Peak RSS (MiB) |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| Main | `a1_arx32` | `none` | 96 (1.00×) | 2.33 (1.00×) | 3.124s | 1.00× | 182.7 |
| Main | `a1_arx32` | `mba-linear` | 141 (1.47×) | 4.08 (1.76×) | 0.996s | 0.32× | 184.8 |
| Main | `a1_arx32` | `mba-opaque` | 263 (2.74×) | 11.08 (4.77×) | `>=180s` (TO) | `>=57.6×` | 253.9 |
| Main | `a1_arx32` | `mba-poly` | 337 (3.51×) | 17.54 (7.55×) | 0.979s | 0.31× | 185.4 |
| Main | `a1_arx32` | `mba-combined` | 465 (4.84×) | 25.75 (11.08×) | `>=180s` (TO) | `>=57.6×` | 470.2 |
| Main | `a2_arx64` | `none` | 87 (1.00×) | 1.61 (1.00×) | 0.632s | 1.00× | 182.7 |
| Main | `a2_arx64` | `mba-linear` | 106 (1.22×) | 2.32 (1.44×) | 0.105s | 0.17× | 182.0 |
| Main | `a2_arx64` | `mba-opaque` | 166 (1.91×) | 4.68 (2.91×) | `>=180s` (TO) | `>=284.7×` | 232.4 |
| Main | `a2_arx64` | `mba-poly` | 265 (3.05×) | 7.02 (4.36×) | 0.134s | 0.21× | 182.2 |
| Main | `a2_arx64` | `mba-combined` | 339 (3.90×) | 10.68 (6.64×) | 73.149s | 115.71× | 439.6 |
| Main | `b1_staged32` | `none` | 159 (1.00×) | 174.7 (1.00×) | 0.968s | 1.00× | 196.8 |
| Main | `b1_staged32` | `mba-linear` | 214 (1.35×) | 292.7 (1.68×) | 51.388s | 53.10× | 272.7 |
| Main | `b1_staged32` | `mba-opaque` | 411 (2.59×) | 477.1 (2.73×) | 67.651s | 69.90× | 536.8 |
| Main | `b1_staged32` | `mba-poly` | 472 (2.97×) | 964.5 (5.52×) | 55.318s | 57.16× | 264.3 |
| Main | `b1_staged32` | `mba-combined` | 704 (4.43×) | 1060.5 (6.07×) | `>=180s` (TO) | `>=186.0×` | 1073.9 |
| Main | `b2_staged64` | `none` | 248 (1.00×) | 81.3 (1.00×) | 0.872s | 1.00× | 194.7 |
| Main | `b2_staged64` | `mba-linear` | 333 (1.34×) | 146.2 (1.80×) | 2.854s | 3.27× | 256.4 |
| Main | `b2_staged64` | `mba-opaque` | 613 (2.47×) | 301.2 (3.71×) | 90.036s | 103.28× | 489.0 |
| Main | `b2_staged64` | `mba-poly` | 730 (2.94×) | 583.0 (7.17×) | 2.500s | 2.87× | 246.9 |
| Main | `b2_staged64` | `mba-combined` | 1136 (4.58×) | 654.9 (8.06×) | `>=180s` (TO) | `>=206.5×` | 1138.6 |
| Main | `c1_feistel64` | `none` | 78 (1.00×) | 2.27 (1.00×) | 0.536s | 1.00× | 181.2 |
| Main | `c1_feistel64` | `mba-linear` | 98 (1.26×) | 3.10 (1.37×) | 0.531s | 0.99× | 181.8 |
| Main | `c1_feistel64` | `mba-opaque` | 167 (2.14×) | 7.08 (3.12×) | 0.664s | 1.24× | 184.5 |
| Main | `c1_feistel64` | `mba-poly` | 260 (3.33×) | 10.19 (4.49×) | 0.453s | 0.84× | 181.9 |
| Main | `c1_feistel64` | `mba-combined` | 343 (4.40×) | 16.49 (7.27×) | 40.675s | 75.87× | 239.5 |
| Ctrl | `d1_ctrl32` | `none` → `mba-combined` | 108 → 292 (2.70×) | 2.46 → 7.56 (3.07×) | 0.083s → 0.442s | 1.00× → 5.33× | 180.7 → 190.2 |
| Probe | `e1_sum32` | `none` | 66 (1.00×) | 2.23 (1.00×) | 7.399s | 1.00× | 189.2 |
| Probe | `e1_sum32` | `mba-linear` | 122 (1.85×) | 4.79 (2.15×) | 0.386s | 0.05× | 179.8 |
| Probe | `e1_sum32` | `mba-opaque` | 316 (4.79×) | 13.04 (5.84×) | `>=180s` (TO) | `>=24.3×` | 342.2 |
| Probe | `e1_sum32` | `mba-poly` | 390 (5.91×) | 24.59 (11.01×) | 0.313s | 0.04× | 179.5 |
| Probe | `e1_sum32` | `mba-combined` | 597 (9.05×) | 36.53 (16.37×) | `>=180s` (TO) | `>=24.3×` | 591.2 |

*(All `bb_delta = 0`, `cfg_edges_delta = 0`, `max_active = 2` on solved runs; full 35-row breakdown in [`results/summary_table.csv`](../results/summary_table.csv).)*

### 2. Hypothesis Evaluation

1. **Confirmed — Zero path explosion; 100% of cost lands in fork-step latency and solver memory.**
   - Every solved run (`56/56`) kept identical `steps_completed` and state counts (`max_active=2`, `final_returned=5/3/4/5/3/5/2`, `deadended=0`, `errored=0`).
   - As shown in [`fig4_step_latency_profile.png`](../results/figures/fig4_step_latency_profile.png), non-fork loop steps stay flat at `~2–4 ms` regardless of obfuscation (`B1` steps `1–64`, `66–129`, `131–194`), while latency spikes occur exclusively at conditional branch forks (`A2` step 5; `B1` steps `65`, `130`, `195`).
   - Memory footprint scaled strongly only when opaque zero terms entered solver queries ([`fig2_timeout_and_rss.png`](../results/figures/fig2_timeout_and_rss.png)): median peak RSS jumped from `182.8 MiB` (`none`) to `253.9 MiB` (`mba-opaque`, max `536.8 MiB`) and `470.2 MiB` (`mba-combined`, max `1138.6 MiB` on `b2_staged64`).

2. **Falsified Sub-Hypothesis — Why `mba-poly` (`0/14` timeouts) Collapsed to `mba-linear` (`0/14` timeouts).**
   - Contrary to the initial hypothesis that `mba-poly` (`f⁻¹(f(Linear))`) would generate heavier bit-blasting pressure than `mba-linear`, `mba-poly` tracked `mba-linear` almost 1:1 across all 7 challenges (e.g., `a1`: `0.979s` vs. `0.996s`; `b1`: `55.3s` vs. `51.4s`; `b2`: `2.50s` vs. `2.85s`; `e1`: `0.313s` vs. `0.386s`), despite `2.0–3.2×` higher native/byte overhead.
   - **Root cause verified directly in Z3 (`z3.With("simplify", som=True, flat=True)`)**: Z3's sum-of-monomials (`som`) algebraic simplifier distributes polynomial multiplications and cancels $f^{-1}(f(x)) \rightarrow x$ cleanly over $\mathbb{Z}/(2^n)$:
     - `mba-poly core finv(f(x)) == 0x12345678` simplifies immediately to `[[x == 305419896]]` (`18` chars).
     - `mba-poly full finv(f(lin)) == 0x12345678` strips the entire outer `f⁻¹(f(·))` shell, leaving only the inner `LinearMBA` identity (`96` chars).

3. **Confirmed Synergy — Why `mba-opaque` (`43%` TO) and `mba-combined` (`57%` TO) Dominate.**
   - Adding the 4-minterm opaque zero $Z(a,b) = (a \land \neg b) + (\neg a \land b) + (a \land b) + \neg(a \lor b) + 1$ defeats `som` cancellation because bitwise terms cannot cancel across arithmetic addition (`len=137` for `(a+b)+Z`), producing `6/14` timeouts (`a1`, `a2`, `e1`) and `70–103×` slowdowns on `b1`/`b2`.
   - Injecting $Z(a,b)$ *between* $f$ and $f^{-1}$ in `mba-combined` ($f^{-1}(f(\text{Linear}) + Z)$) blocks $f^{-1} \circ f$ cancellation and forces `som` expansion to multiply $Z$'s 4 bitwise minterms against quadratic polynomial terms (`len=656` even for a single `add`), raising timeouts to **`8/14` (`57%`)** and slowing the remaining non-control challenges (`a2`: `115.7×`, `c1`: `75.9×`).

4. **Negative Finding on Multi-Word ARX (`A1`, `A2`, `E1`) Under Pure `mba-linear` / `mba-poly`.**
   - On `a1_arx32`, `a2_arx64`, and `e1_sum32`, `mba-linear` and `mba-poly` solved **3.1×–24× faster** than `none` (`0.32×`, `0.17×`, `0.05×`), whereas on constant-keyed `b1_staged32` they slowed `angr` by `53–57×`.
   - Mechanistically, rewriting `a + b` as `(a ^ b) + 2*(a & b)` exposes carry-generation structure `(a & b)` to Z3's bit-vector/SAT preprocessor differently than an opaque `+` adder tree; whether that speeds up or slows down solving depends on the constraint structure (coupled multi-word ARX vs. sequential concrete-keyed stages).

5. **Control (`D1`) Isolates Mixing Surface.**
   - `d1_ctrl32` (0 `add`s in mixing, 1 symbolic `add` at final check) stayed sub-second across all 5 modes (`0.083s → 0.442s`, `0` timeouts), confirming that multi-round `add` mixing — not merely the final comparison check — is required for multi-order-of-magnitude resistance.

### 3. Answering the Research Question (Budget Trade-Off)
As visualized in [`fig3_overhead_pareto.png`](../results/figures/fig3_overhead_pareto.png):
- **Tighter budget (`<= 3×` code size, `<= 5×` native runtime):** **`mba-opaque`** sits on the Pareto frontier (`1.91×–2.74×` `check()` bytes and `2.73×–4.77×` native runtime on `A1–B2`), achieving `43%` timeout rate (`>=58×` to `>=285×` on `A1`/`A2`, `70–103×` on `B1`/`B2`), failing mainly on low-add `C1` (`1.24×`, only 2 `add`s in `check`).
- **Maximum resistance (`4×–5×` code size, `6×–11×` native runtime on `A1–C1`):** **`mba-combined`** pushes timeouts to `57%` (`A1`, `B1`, `B2`, `E1`), forces `76×` slowdown even on 2-`add` `C1` (`116×` on `A2`), and drives solver RSS up to `1.14 GiB`.
- **`mba-poly` alone (`f⁻¹(f(Linear))` without opaque perturbation):** Strictly Pareto-dominated by `mba-opaque` and `mba-combined` — paying `3.0×–5.9×` size and `4.4×–11.0×` runtime overhead for `0%` timeouts and `0.04×–0.84×` speedups on `A1`/`A2`/`C1`/`E1`.

## Caveats / Handoff
- **Claim B (Out of Scope / Limitations):** Actual human reverse-engineering solvability of the obfuscated variants was **not** measured; Claim A covers only IR CFG invariance and syntactic/machine-code bloat.
- **Toolchain & solver specificity:** Results are specific to `LLVM 18.1.3`, `angr 10.0.8`, `z3 5.4.1`, and `ROUNDS`-calibrated ARX/Feistel challenges without `mul` or lookup tables. Different SMT solvers or custom deobfuscators (e.g., MBA-Blast / `SiMBA`) may behave differently.
- **Core scope complete:** All Core empirical work items (`01`–`14`) are complete and ready to assemble into the final coursework report.
