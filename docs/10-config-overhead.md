# Report 10 — Corpus Configuration Build, Claim A IR/Size Metrics, & Runtime Overhead

## Metadata
- **Schedule Row**: Configuration build script (5 modes, size/runtime overhead + Claim A IR metrics) (Core, Week 3)
- **Status**: Done
- **Produced / Referenced Artifacts**:
  - Orchestration & measurement script: [`scripts/build_and_measure_corpus.py`](../scripts/build_and_measure_corpus.py)
  - In-process native benchmark driver: [`scripts/bench_check_driver.c`](../scripts/bench_check_driver.c)
  - Claim A IR & code-size dataset (70 rows): [`results/claim_a_metrics.csv`](../results/claim_a_metrics.csv)
  - Native runtime overhead dataset (35 rows): [`results/runtime_overhead.csv`](../results/runtime_overhead.csv)
  - Compiled 35-binary artifact tree (untracked): `build/corpus/<stem>/<stem>.<mode>`

## Clues
- From [09-challenge-corpus.md](09-challenge-corpus.md), all 7 calibrated challenges (`A1`–`E1`) build cleanly across the 5 configurations (`none`, `mba-linear`, `mba-opaque`, `mba-poly`, `mba-combined`) and pass differential testing.
- Measuring native execution time via full process spawning (`read(0, ...)` from Python) would be dominated by ~1–2 ms OS `fork`/`exec` overhead, hiding sub-microsecond differences in `check()`. Redefining `main` to `challenge_main` with `objcopy --redefine-sym` preserves `check()`'s compiled `.o` machine code byte-for-byte while enabling high-iteration in-process timing on the valid secret input (exercising all stages of `B1`/`B2`).
- Per [methodology-risks.md](methodology-risks.md#risk-4-unfalsifiable-human-solvability-proxy-claim), Claim A requires reporting both `module` and isolated `check()` IR instruction deltas alongside exact CFG invariance (`bb_delta == 0`, `cfg_edges_delta == 0`).

## Actions Taken
1. Implemented [`scripts/bench_check_driver.c`](../scripts/bench_check_driver.c) (`CLOCK_MONOTONIC`, warmup pass, compiler pointer barrier `asm volatile("" : "+r"(p) :: "memory")`, `ok == iters` assertion per batch).
2. Implemented [`scripts/build_and_measure_corpus.py`](../scripts/build_and_measure_corpus.py) to:
   - Rebuild `build/MbaPass.so` and run [`scripts/build_pipeline.sh`](../scripts/build_pipeline.sh) across all 7 challenges into `build/corpus/`.
   - Run `diff-test` via [`scripts/keygen_helper.py`](../scripts/keygen_helper.py) across all 35 binaries.
   - Extract `ir_insns`, `bb_count`, `cfg_edges`, `add32_64`, `asm_insns`, `obj_text_bytes`, `check` symbol size (`readelf -sW`), and full ELF byte size into [`results/claim_a_metrics.csv`](../results/claim_a_metrics.csv).
   - Measure 5-batch native latency (`5,000,000` iters/batch for `A1`, `A2`, `C1`, `D1`, `E1`; `200,000` iters/batch for looped `B1`, `B2`) into [`results/runtime_overhead.csv`](../results/runtime_overhead.csv).
3. Executed:
   ```bash
   python3 scripts/build_and_measure_corpus.py
   ```

## Results & Conclusions

1. **Claim A — Exact CFG invariance verified across all 70 rows (`7 × 2 scopes × 5 modes`).**
   - Every build across `none`, `mba-linear`, `mba-opaque`, `mba-poly`, and `mba-combined` satisfied `bb_delta == 0` and `cfg_edges_delta == 0` for both `module` and `check()`.
   - Every challenge produced `5/5` distinct `check()` disassemblies and `5/5` native `diff-test` passes (`35/35`).

2. **Claim A — `check()` Algebraic Bloat & Code Size Scaling.**

   | Challenge | Mode | `IR_Insns` (Ratio) | `BB` / `Edges` | `Asm_Insns` (Ratio) | `check()` Bytes (Ratio) | `.text` Bytes |
   | --- | --- | ---: | ---: | ---: | ---: | ---: |
   | `a1_arx32` | `none` | 31 (1.000×) | 5 / 6 | 30 (1.000×) | 96 (1.000×) | 145 |
   | `a1_arx32` | `mba-linear` | 43 (1.387×) | 5 / 6 | 44 (1.467×) | 141 (1.469×) | 193 |
   | `a1_arx32` | `mba-opaque` | 78 (2.516×) | 5 / 6 | 85 (2.833×) | 263 (2.740×) | 321 |
   | `a1_arx32` | `mba-poly` | 75 (2.419×) | 5 / 6 | 76 (2.533×) | 337 (3.510×) | 401 |
   | `a1_arx32` | `mba-combined` | 122 (3.935×) | 5 / 6 | 122 (4.067×) | 465 (4.844×) | 529 |
   | `a2_arx64` | `none` → `mba-combined` | 16 → 61 (3.812×) | 5 / 6 | 25 → 93 (3.720×) | 87 → 339 (3.897×) | 145 → 401 |
   | `b1_staged32` | `none` → `mba-combined` | 34 → 166 (4.882×) | 9 / 14 | 46 → 179 (3.891×) | 159 → 704 (4.428×) | 213 → 757 |
   | `b2_staged64` | `none` → `mba-combined` | 45 → 221 (4.911×) | 11 / 18 | 68 → 305 (4.485×) | 248 → 1136 (4.581×) | 305 → 1185 |
   | `c1_feistel64` | `none` → `mba-combined` | 19 → 64 (3.368×) | 5 / 6 | 24 → 97 (4.042×) | 78 → 343 (4.397×) | 123 → 395 |
   | `d1_ctrl32` | `none` → `mba-combined` | 32 → 77 (2.406×) | 5 / 6 | 34 → 81 (2.382×) | 108 → 292 (2.704×) | 161 → 353 |
   | `e1_sum32` | `none` → `mba-combined` | 26 → 163 (6.269×) | 5 / 6 | 23 → 159 (6.913×) | 66 → 597 (9.045×) | 129 → 657 |

   - **Full ELF size artifact:** Linked ELF binaries stayed `16,072 B` (`16,104 B` for `c1_feistel64`) across all 5 modes (`elf_bytes_ratio = 1.000`) because `.text` sits well inside a single 4 KB ELF page. Symbol-level `check_bytes` (`readelf -sW`) and `.text` bytes (`objdump -h`) are therefore the true code-size overhead metrics (detailed per-mode numbers in [`results/claim_a_metrics.csv`](../results/claim_a_metrics.csv)).
   - Notice `mba-poly` has slightly *fewer* IR instructions than `mba-opaque` (`+11` vs. `+11.5..+12` per transformed `add`), yet larger machine-code byte size (`337 B` vs. `263 B` on `a1_arx32`) because 32/64-bit immediate `imul` encodings are longer in x86-64 than bitwise/add instructions.

3. **Native Runtime Overhead (`median_ns` and ratio vs. `none`, 5 batches).**

   | Challenge | `none` Med (ns) | `mba-linear` | `mba-opaque` | `mba-poly` | `mba-combined` | Max IQR / Med |
   | --- | ---: | ---: | ---: | ---: | ---: | ---: |
   | `a1_arx32` | 2.325 | 4.082 (1.756×) | 11.078 (4.765×) | 17.540 (7.545×) | 25.749 (11.076×) | 3.4% |
   | `a2_arx64` | 1.608 | 2.317 (1.441×) | 4.684 (2.913×) | 7.015 (4.362×) | 10.684 (6.644×) | 5.2% |
   | `b1_staged32` | 174.727 | 292.725 (1.675×) | 477.110 (2.731×) | 964.522 (5.520×) | 1060.508 (6.070×) | 7.5% |
   | `b2_staged64` | 81.280 | 146.203 (1.799×) | 301.186 (3.706×) | 582.993 (7.173×) | 654.855 (8.057×) | 2.5% |
   | `c1_feistel64` | 2.269 | 3.100 (1.366×) | 7.083 (3.122×) | 10.192 (4.492×) | 16.488 (7.266×) | 2.6% |
   | `d1_ctrl32` | 2.460 | 3.155 (1.282×) | 4.708 (1.914×) | 5.407 (2.198×) | 7.558 (3.072×) | 2.2% |
   | `e1_sum32` | 2.232 | 4.793 (2.147×) | 13.035 (5.840×) | 24.585 (11.014×) | 36.530 (16.366×) | 1.6% |

   - Across the entire corpus, runtime overhead scales monotonically with transformation complexity: `1.28×–2.15×` (`mba-linear`), `1.91×–5.84×` (`mba-opaque`), `2.20×–11.01×` (`mba-poly`), and `3.07×–16.37×` (`mba-combined`).
   - Absolute native latency remains tiny even under `mba-combined` (`7.56 ns–36.53 ns` for `A1`/`A2`/`C1`/`D1`/`E1`; `655 ns–1.06 µs` for 32/64-round `B2`/`B1`).
   - `d1_ctrl32` exhibits the smallest overhead (`3.072×` combined) because only 2 `add`s are transformed, while `e1_sum32` exhibits the largest (`16.366×` combined) because 6 out of 23 baseline instructions are `add`s (`26%` add density).

## Caveats / Handoff
- **In-process benchmark floor & WSL2 variance**: `bench_check_driver.c` includes function-call/barrier overhead and `g_sink = 1` volatile store on the valid path, which slightly compresses ratios on tiny 2 ns functions (`none` includes that constant floor). WSL2 scheduling produced `0.2%–7.5%` batch IQR relative to median across all 35 runs.
- **Data-cache / branch-predictor warmth**: Valid-input tight loops run warm in L1I/L1D with predictable branches; real single-shot cold invocations would add cache-miss latency equally across configs.
- **Ready for Row 11 & Row 12**: All 35 verified binaries in `build/corpus/<stem>/<stem>.<mode>` are ready for the isolated-subprocess `angr` measurement harness (Row 11) and full corpus × config × reps execution (Row 12).
