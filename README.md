# Empirical Evaluation of MBA & Opaque-Constant LLVM Obfuscation Against `angr`/`Z3`

Coursework CTF / Reverse Engineering experiment evaluating how custom, CFG-preserving LLVM 18 IR obfuscation transformations affect symbolic execution cost (`angr`/`Z3`) under controlled code-size and runtime-overhead budgets.

## CTF Topic & Research Question

- **Topic:** Empirical evaluation of symbolic execution resistance for an out-of-tree LLVM 18 obfuscation pass combining Mixed Boolean-Arithmetic (MBA) substitutions and opaque constants, measured on a 7-challenge 32/64-bit C corpus using `angr` and `Z3` (`QF_BV`).
- **Research Question:** Given a fixed native runtime overhead and code-size budget, which transformation or combination (`mba-linear`, `mba-opaque`, `mba-poly`, `mba-combined`) most significantly increases symbolic execution solving cost (step latency, solver timeout rate, and peak memory) without introducing new control-flow branches?
- **Scope Split:**
  - **Claim A (Measured):** Every pass configuration strictly preserves IR basic-block and CFG-edge counts (`bb_delta == 0`, `cfg_edges_delta == 0`) while introducing measurable IR/machine-code bloat.
  - **Claim B (Out of Scope / Limitations):** Actual human reverse-engineering difficulty of obfuscated binaries is not measured here; the `<30 min` manual-solvability target applies only as a pre-obfuscation design criterion for the baseline corpus.

## Obfuscation Modes & Ablation Nesting

[`src/mba_pass.cpp`](src/mba_pass.cpp) rewrites 32-bit and 64-bit `Instruction::Add` via four registered pass names alongside the unobfuscated baseline:

| Mode (`-passes=...`) | Transformation for $a + b$ ($\bmod\ 2^n$, $n \in \{32, 64\}$) | Role |
| --- | --- | --- |
| `none` | $a + b$ (baseline `-O2` SSA IR) | Unobfuscated baseline |
| `mba-linear` | $(a \oplus b) + ((a \land b) \ll 1)$ | Linear MBA |
| `mba-opaque` | $(a + b) + Z(a, b)$ where $Z(a,b) = (a\land\neg b)+(\neg a\land b)+(a\land b)+\neg(a\lor b)+1 \equiv 0$ | Isolated opaque constant (4-minterm zero) |
| `mba-poly` | $f^{-1}\big(f(\text{LinearMBA}(a, b))\big)$, quadratic permutation $f(x) = a_2 x^2 + a_1 x + a_0$ | Polynomial MBA nested over linear MBA |
| `mba-combined` | $f^{-1}\big(f(\text{LinearMBA}(a, b)) + Z(a, b)\big)$ | Polynomial MBA + opaque zero injection |

```text
none ─▶ mba-linear ─▶ mba-poly (f⁻¹(f(Linear))) ─▶ mba-combined (f⁻¹(f(Linear) + Z))
none ─▶ mba-opaque ((a + b) + Z)                    [isolated opaque-constant arm]
```

## Repository Map

| Path | Contents |
| --- | --- |
| [`src/`](src/) | Out-of-tree LLVM 18 plugin [`src/mba_pass.cpp`](src/mba_pass.cpp) (~200 LOC, `PassInfoMixin`, 4 pass modes) |
| [`corpus/`](corpus/) | Shared header [`corpus/common.h`](corpus/common.h) + 7 C challenges (`a1_arx32`, `a2_arx64`, `b1_staged32`, `b2_staged64`, `c1_feistel64`, `d1_ctrl32`, `e1_sum32`) |
| [`scripts/`](scripts/) | Build/verify pipeline ([`build_pipeline.sh`](scripts/build_pipeline.sh), [`ir_metrics.py`](scripts/ir_metrics.py)), calibration/keygen helpers, native benchmark driver, `angr` harness ([`run_angr_harness.py`](scripts/run_angr_harness.py), [`angr_worker.py`](scripts/angr_worker.py)), and plotting/analysis ([`analyze_results.py`](scripts/analyze_results.py)) |
| [`tests/`](tests/) | Z3 `QF_BV` equivalence oracle ([`verify_mba_z3.py`](tests/verify_mba_z3.py)), 32/64-bit correctness suite ([`test_correctness.c`](tests/test_correctness.c)), ARX/const-operand smoke test ([`test_pipeline_arx.c`](tests/test_pipeline_arx.c)), and early `optnone`/fold-away probe |
| [`results/`](results/) | Collected CSVs ([`claim_a_metrics.csv`](results/claim_a_metrics.csv), [`runtime_overhead.csv`](results/runtime_overhead.csv), [`angr_runs.csv`](results/angr_runs.csv), [`summary_table.csv`](results/summary_table.csv)), per-step traces (`results/steps/`), and 300-DPI charts (`results/figures/`) |
| [`docs/`](docs/) | Lab-notebook index ([`docs/README.md`](docs/README.md)), [`methodology-risks.md`](docs/methodology-risks.md), and per-stage technical reports (`06`–`14`) |
| [`crackme/`](crackme/) | Week-1 Z3 bit-vector warm-up crackmes and solver scripts |
| [`CMakeLists.txt`](CMakeLists.txt) | CMake configuration building `MbaPass.so` against prebuilt LLVM 18 |
| [`pyproject.toml`](pyproject.toml) / [`uv.lock`](uv.lock) | Pinned Python environment specification (`uv`) |

*(Note: `build/` is generated locally during compilation and excluded from git via [`.gitignore`](.gitignore).)*

## Prerequisites & Verified Environment

- **OS / Target:** Linux `x86_64` (tested on Ubuntu WSL2 `6.6.87.2-microsoft-standard-WSL2`)
- **Compiler & Binary Tools:** Prebuilt `clang-18`, `opt-18`, `llc-18` (`Ubuntu LLVM 18.1.3`), `GNU binutils 2.42` (`objdump`, `objcopy`, `readelf`), `CMake >= 3.28`
- **Python Environment:** Python `3.12` via `uv`, pinning `angr==10.0.8`, `pyvex==10.0.8`, `z3-solver==5.4.1.0`, `matplotlib==3.11.2`

## Reproducible Build & Verification Commands

Run all commands from the repository root:

### 1. Setup Python Environment & Build the LLVM Pass Plugin

```bash
uv sync
cmake -B build && cmake --build build
```

This produces `build/MbaPass.so`.

### 2. Verify Pass Semantics (Z3 `QF_BV`) & 4-Step Pipeline Survival

```bash
# Formal equivalence of MBA & polynomial inverse identities (32-bit & 64-bit)
.venv/bin/python tests/verify_mba_z3.py

# Unified 4-step pipeline: clang (-disable-llvm-passes) -> opt default<O2> -> opt mba-* -> llc -O2 -relocation-model=pic
./scripts/build_pipeline.sh tests/test_correctness.c /tmp/pipe_corr --verify-fn add32,add64 --run-check
./scripts/build_pipeline.sh tests/test_pipeline_arx.c /tmp/pipe_arx --verify-fn add_const32,add_const64,arx_mix32,arx_mix64 --run-check
```

### 3. Build All 35 Corpus Binaries & Measure Claim A / Native Runtime Overhead

```bash
python3 scripts/build_and_measure_corpus.py
```

Outputs `build/corpus/<challenge>/<challenge>.<mode>`, runs `35/35` native differential tests, and writes [`results/claim_a_metrics.csv`](results/claim_a_metrics.csv) and [`results/runtime_overhead.csv`](results/runtime_overhead.csv).

### 4. Run the `angr` Symbolic Execution Benchmark

```bash
# Quick single-challenge smoke run (~20s)
.venv/bin/python scripts/run_angr_harness.py \
  --challenges d1_ctrl32 --reps 1 --timeout 30 \
  --out-csv /tmp/smoke_angr.csv --steps-dir /tmp/smoke_steps

# Full 70-run benchmark (7 challenges x 5 modes x 2 reps, T = 180s; ~1h wall-clock, supports --resume)
.venv/bin/python scripts/run_angr_harness.py \
  --build-root build/corpus --out-csv results/angr_runs.csv \
  --steps-dir results/steps --reps 2 --timeout 180
```

### 5. Regenerate Merged Summary Table & Figures

```bash
.venv/bin/python scripts/analyze_results.py
```

Produces [`results/summary_table.csv`](results/summary_table.csv) and all four figures under [`results/figures/`](results/figures/).
