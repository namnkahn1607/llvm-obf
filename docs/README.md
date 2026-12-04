# Experiment Lab Notebook (`docs/`)

This directory tracks reproducible lab reports for each technical work item and Checkpoint gate in the **Core** schedule ([`.agent/schedule.md`](../.agent/schedule.md)). Non-technical meta-tasks (`Viết report`, `Buffer sửa/polish`) are intentionally omitted here and captured directly in the final coursework report.

- Cross-cutting methodology risks and empirical verification checks: [methodology-risks.md](methodology-risks.md)

## Core Work Index

| ID | Schedule Item | Report | Status |
| --- | --- | --- | --- |
| 01 | Setup toolchain (prebuilt LLVM 18, CMake skeleton out-of-tree pass) | `01-toolchain-setup.md` | Pending report |
| 02 | Z3 bit-vector: 5 crackmes | `02-z3-bitvector.md` | Pending report |
| 03 | `angr` basics on 3–4 crackmes, path explosion | `03-angr-basics.md` | Pending report |
| 04 | **Checkpoint 1** | `04-checkpoint-1.md` | Pending report |
| 05 | MBA literature review (Zhou et al. / MBA-Blast) | `05-mba-literature.md` | Pending report |
| 06 | Early experiment: `optnone`-skip & fold-away | [06-optnone-fold-away.md](06-optnone-fold-away.md) | Done |
| 07 | MBA + opaque-constant pass (~150–200 LOC) & correctness testing | `07-mba-opaque-pass.md` | Pending |
| 08 | Build/verify pipeline (`.ll` diff + `objdump`) | `08-build-verify-pipeline.md` | Pending |
| 09 | Challenge corpus (5–8 challenges, 32/64-bit, cross-dependency) | `09-challenge-corpus.md` | Pending |
| 10 | Configuration build script & size/runtime overhead | `10-config-overhead.md` | Pending |
| 11 | `angr` harness (state count + `step_duration`) | `11-angr-harness.md` | Pending |
| 12 | Corpus × configuration execution & raw data | `12-experiment-run.md` | Pending |
| 13 | **Checkpoint 2** | `13-checkpoint-2.md` | Pending |
| 14 | Data analysis (tables & charts) | `14-data-analysis.md` | Pending |

## Report Template

Each report follows a fixed structure to keep findings tied directly to verifiable artifacts:

1. **Metadata**: Schedule row, status, produced/referenced artifacts, and environment/version deltas.
2. **Clues**: Prior facts and constraints relevant to this work (linked to earlier reports, not duplicated).
3. **Actions Taken**: Reproducible commands (run from repo root) and referenced repository source files.
4. **Results & Conclusions**: Empirical observations and conclusions derived from produced artifacts, separating verified facts from hypotheses.
5. **Caveats / Handoff**: Known limitations, unverified cases, and inputs passed to downstream works.
