#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT_DIR="$ROOT_DIR/out"
ARCHIVE_PATH="$OUT_DIR/24021530_INT3307E_Scripts.zip"

mkdir -p "$OUT_DIR"
rm -f "$ARCHIVE_PATH"

cd "$ROOT_DIR"
zip -r "$ARCHIVE_PATH" \
  CMakeLists.txt \
  pyproject.toml \
  uv.lock \
  .python-version \
  README.md \
  src/mba_pass.cpp \
  corpus \
  scripts \
  tests \
  case_study/bloatware/deobfuscate_wrapper.mjs \
  case_study/bloatware/extract_conditions.py \
  case_study/bloatware/solve_bloatware.py \
  case_study/bloatware/bench_z3_blowup.py \
  results/angr_runs.csv \
  results/claim_a_metrics.csv \
  results/runtime_overhead.csv \
  results/summary_table.csv \
  -x "*/__pycache__/*" "*.pyc" "*.pyo" "*.o" "*.so"

printf 'Created: %s\n' "$ARCHIVE_PATH"
ls -lh "$ARCHIVE_PATH"
printf 'Entry count: %s\n' "$(unzip -Z1 "$ARCHIVE_PATH" | wc -l)"
