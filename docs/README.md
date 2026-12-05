# Experiment Lab Notebook (`docs/`)

This directory tracks reproducible lab reports for each technical work item and Checkpoint gate in the **Core** schedule. Non-technical meta-tasks are intentionally omitted here and captured directly in the final coursework report.

- Cross-cutting methodology risks and empirical verification checks: [methodology-risks.md](methodology-risks.md)

## Core Work Index

| ID | Schedule Item | Report | Status |
| --- | --- | --- | --- |
| 01 | Setup toolchain (prebuilt LLVM 18, CMake skeleton out-of-tree pass) | — | Done |
| 02 | Z3 bit-vector: 5 crackmes | — | Done |
| 03 | `angr` basics on 3–4 crackmes, path explosion | — | Done |
| 04 | **Checkpoint 1** | — | Done |
| 05 | MBA literature review (Zhou et al. / MBA-Blast) | — | Done |
| 06 | Early experiment: `optnone`-skip & fold-away | [06-optnone-fold-away.md](06-optnone-fold-away.md) | Done |
| 07 | MBA + opaque-constant pass (~150–200 LOC) & correctness testing | [07-mba-opaque-pass.md](07-mba-opaque-pass.md) | Done |
| 08 | Build/verify pipeline (`.ll` diff, exact CFG/IR metrics, `objdump`) | [08-build-verify-pipeline.md](08-build-verify-pipeline.md) | Done |
| 09 | Challenge corpus (7 challenges: A1–E1, 32/64-bit, calibration & differential tests) | [09-challenge-corpus.md](09-challenge-corpus.md) | Done |
| 10 | Configuration build script (5 modes, size/runtime overhead + Claim A IR metrics) | [10-config-overhead.md](10-config-overhead.md) | Done |
| 11 | `angr` harness (state count, `step_duration`, subprocess peak RSS) | [11-angr-harness.md](11-angr-harness.md) | Done |
| 12 | Corpus × configuration execution & raw data | [12-experiment-run.md](12-experiment-run.md) | Done |
| 13 | **Checkpoint 2** | — (verified in [12-experiment-run.md](12-experiment-run.md)) | Done |
| 14 | Data analysis (tables & charts) | [14-data-analysis.md](14-data-analysis.md) | Done |

## Report Template

Each report follows a fixed structure to keep findings tied directly to verifiable artifacts:

1. **Metadata**: Schedule row, status, produced/referenced artifacts, and environment/version deltas.
2. **Clues**: Prior facts and constraints relevant to this work (linked to earlier reports, not duplicated).
3. **Actions Taken**: Reproducible commands (run from repo root) and referenced repository source files.
4. **Results & Conclusions**: Empirical observations and conclusions derived from produced artifacts, separating verified facts from hypotheses.
5. **Caveats / Handoff**: Known limitations, unverified cases, and inputs passed to downstream works.
