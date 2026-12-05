#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
IR_METRICS_PY="$SCRIPT_DIR/ir_metrics.py"

usage() {
    cat <<'EOF'
Usage: build_pipeline.sh <src.c> <out_dir> [options]

Options:
  --modes <csv>       Comma-separated modes (default: none,mba-linear,mba-opaque,mba-poly,mba-combined)
  --verify-fn <csv>   Disassemble and check per-function instruction counts & distinct SHA-256 hashes
  --cflags <flags>    Extra compiler flags passed to clang-18 (e.g. "-DROUNDS=8")
  --run-check         Execute built binaries and diff stdout against 'none'
  --build-plugin      Rebuild build/MbaPass.so before running
  --plugin <path>     Path to MbaPass.so (default: <repo>/build/MbaPass.so)
EOF
    exit 1
}

if [[ $# -lt 2 ]]; then
    usage
fi

SRC="$1"
OUT_DIR="$2"
shift 2

MODES_CSV="none,mba-linear,mba-opaque,mba-poly,mba-combined"
VERIFY_FNS_CSV=""
CFLAGS_STR=""
RUN_CHECK=0
BUILD_PLUGIN=0
PLUGIN="$REPO_ROOT/build/MbaPass.so"

while [[ $# -gt 0 ]]; do
    case "$1" in
    --modes)
        MODES_CSV="$2"
        shift 2
        ;;
    --verify-fn)
        VERIFY_FNS_CSV="$2"
        shift 2
        ;;
    --cflags)
        CFLAGS_STR="$2"
        shift 2
        ;;
    --run-check)
        RUN_CHECK=1
        shift
        ;;
    --build-plugin)
        BUILD_PLUGIN=1
        shift
        ;;
    --plugin)
        PLUGIN="$2"
        shift 2
        ;;
    -h | --help)
        usage
        ;;
    *)
        echo "[ERROR] Unknown option: $1" >&2
        usage
        ;;
    esac
done

if [[ ! -f "$SRC" ]]; then
    echo "[ERROR] Source file not found: $SRC" >&2
    exit 1
fi

if [[ "$BUILD_PLUGIN" -eq 1 || ! -f "$PLUGIN" ]]; then
    echo "[INFO] Building MbaPass plugin..."
    cmake -S "$REPO_ROOT" -B "$REPO_ROOT/build" >/dev/null
    cmake --build "$REPO_ROOT/build"
fi

mkdir -p "$OUT_DIR"
STEM="$(basename "${SRC%.*}")"

text_section_bytes() {
    local hex
    hex="$(objdump -h "$1" | awk '$2 == ".text" { print $3; exit }')"
    printf "%d" "0x${hex:-0}"
}

query_ir_metrics() {
    local ll_file="$1"
    if [[ -n "$VERIFY_FNS_CSV" ]]; then
        python3 "$IR_METRICS_PY" "$ll_file" --fn "$VERIFY_FNS_CSV"
    else
        python3 "$IR_METRICS_PY" "$ll_file"
    fi
}

RAW_LL="$OUT_DIR/${STEM}.raw.ll"
OPT_LL="$OUT_DIR/${STEM}.opt.ll"

EXTRA_CFLAGS=()
if [[ -n "$CFLAGS_STR" ]]; then
    read -r -a EXTRA_CFLAGS <<<"$CFLAGS_STR"
fi

clang-18 -S -emit-llvm -O1 -Xclang -disable-llvm-passes "${EXTRA_CFLAGS[@]}" "$SRC" -o "$RAW_LL"
opt-18 -passes="default<O2>" -S "$RAW_LL" -o "$OPT_LL"

declare -A BASE_INSNS BASE_BBS BASE_EDGES
declare -a SCOPES=("module")
if [[ -n "$VERIFY_FNS_CSV" ]]; then
    IFS=',' read -r -a VERIFY_FNS <<<"$VERIFY_FNS_CSV"
    SCOPES+=("${VERIFY_FNS[@]}")
else
    declare -a VERIFY_FNS=()
fi

while IFS=$'\t' read -r scope insns bbs edges _adds; do
    BASE_INSNS["$scope"]="$insns"
    BASE_BBS["$scope"]="$bbs"
    BASE_EDGES["$scope"]="$edges"
done <<<"$(query_ir_metrics "$OPT_LL")"

echo "[CFG] baseline ($STEM.opt.ll): module bbs=${BASE_BBS[module]} edges=${BASE_EDGES[module]} insns=${BASE_INSNS[module]}"

IFS=',' read -r -a MODES <<<"$MODES_CSV"
declare -A TEXT_BYTES MODE_INSNS MODE_BBS MODE_EDGES MODE_ADDS ASM_INSNS ASM_SHA

for mode in "${MODES[@]}"; do
    if [[ "$mode" == "none" ]]; then
        MODE_LL="$OPT_LL"
    else
        MODE_LL="$OUT_DIR/${STEM}.${mode}.ll"
        DIFF_FILE="$OUT_DIR/${STEM}.${mode}.ll.diff"
        opt-18 -load-pass-plugin="$PLUGIN" -passes="$mode" -S "$OPT_LL" -o "$MODE_LL"
        diff -u "$OPT_LL" "$MODE_LL" >"$DIFF_FILE" || true
        if ! grep -qE '^[+-][^+-]' "$DIFF_FILE"; then
            echo "[ERROR] Empty IR diff for mode '$mode' ($DIFF_FILE)" >&2
            exit 1
        fi
    fi

    while IFS=$'\t' read -r scope insns bbs edges adds; do
        MODE_INSNS["$scope:$mode"]="$insns"
        MODE_BBS["$scope:$mode"]="$bbs"
        MODE_EDGES["$scope:$mode"]="$edges"
        MODE_ADDS["$scope:$mode"]="$adds"
        if [[ "$bbs" -ne "${BASE_BBS[$scope]}" || "$edges" -ne "${BASE_EDGES[$scope]}" ]]; then
            echo "[ERROR] CFG invariance violated in '$mode' ($scope): bbs=$bbs (expected ${BASE_BBS[$scope]}), edges=$edges (expected ${BASE_EDGES[$scope]})" >&2
            exit 1
        fi
    done <<<"$(query_ir_metrics "$MODE_LL")"

    if [[ "$mode" != "none" ]]; then
        echo "[CFG] $mode: module bbs=${MODE_BBS[module:$mode]} edges=${MODE_EDGES[module:$mode]} (invariant)"
    fi

    OBJ_FILE="$OUT_DIR/${STEM}.${mode}.o"
    BIN_FILE="$OUT_DIR/${STEM}.${mode}"
    llc-18 -O2 -relocation-model=pic -filetype=obj "$MODE_LL" -o "$OBJ_FILE"
    clang-18 "$OBJ_FILE" -o "$BIN_FILE"
    TEXT_BYTES["$mode"]="$(text_section_bytes "$OBJ_FILE")"
done

if [[ "${#VERIFY_FNS[@]}" -gt 0 ]]; then
    echo "=== Disassembly Survival Check ==="
    printf "%-16s %-14s %6s %-14s %10s\n" "Function" "Mode" "Insns" "SHA256" ".text(B)"
    for fn in "${VERIFY_FNS[@]}"; do
        declare -a FN_HASHES=()
        for mode in "${MODES[@]}"; do
            ASM_FILE="$OUT_DIR/${STEM}.${mode}.${fn}.asm"
            objdump -d -M intel --disassemble="$fn" "$OUT_DIR/${STEM}.${mode}.o" >"$ASM_FILE"
            insns="$(grep -cE '^\s+[0-9a-f]+:' "$ASM_FILE" || true)"
            if [[ "$insns" -eq 0 ]]; then
                echo "[ERROR] Function '$fn' not found in ${STEM}.${mode}.o" >&2
                exit 1
            fi
            full_hash="$(grep -E '^\s+[0-9a-f]+:' "$ASM_FILE" | sha256sum | awk '{print $1}')"
            ASM_INSNS["$fn:$mode"]="$insns"
            ASM_SHA["$fn:$mode"]="${full_hash:0:12}"
            FN_HASHES+=("$full_hash")
            printf "%-16s %-14s %6d %-14s %10d\n" "$fn" "$mode" "$insns" "${full_hash:0:12}" "${TEXT_BYTES[$mode]}"
        done
        unique_count="$(printf '%s\n' "${FN_HASHES[@]}" | sort -u | wc -l)"
        if [[ "$unique_count" -ne "${#MODES[@]}" ]]; then
            echo "[ERROR] Survival collapse detected for '$fn': $unique_count unique hashes across ${#MODES[@]} modes" >&2
            exit 1
        fi
        echo "[PASS - Survival] $fn: $unique_count/${#MODES[@]} distinct disassemblies"
        unset FN_HASHES
    done
fi

METRICS_CSV="$OUT_DIR/${STEM}.metrics.csv"
printf "scope,mode,ir_insns,ir_insns_delta,bb_count,cfg_edges,add32_64,asm_insns,text_bytes,asm_sha256\n" >"$METRICS_CSV"

echo "=== IR Structural Metrics ==="
printf "%-16s %-14s %8s %8s %5s %9s %8s\n" "Scope" "Mode" "IR_Insns" "Delta" "BBs" "CFG_Edges" "Add32/64"
for scope in "${SCOPES[@]}"; do
    for mode in "${MODES[@]}"; do
        insns="${MODE_INSNS[$scope:$mode]}"
        delta=$((insns - BASE_INSNS[$scope]))
        bbs="${MODE_BBS[$scope:$mode]}"
        edges="${MODE_EDGES[$scope:$mode]}"
        adds="${MODE_ADDS[$scope:$mode]}"
        printf "%-16s %-14s %8d %+8d %5d %9d %8d\n" "$scope" "$mode" "$insns" "$delta" "$bbs" "$edges" "$adds"

        asm_insns=""
        asm_sha=""
        if [[ "$scope" != "module" ]]; then
            asm_insns="${ASM_INSNS[$scope:$mode]}"
            asm_sha="${ASM_SHA[$scope:$mode]}"
        fi
        printf "%s,%s,%d,%d,%d,%d,%d,%s,%d,%s\n" \
            "$scope" "$mode" "$insns" "$delta" "$bbs" "$edges" "$adds" \
            "$asm_insns" "${TEXT_BYTES[$mode]}" "$asm_sha" >>"$METRICS_CSV"
    done
done
echo "[INFO] Wrote metrics CSV: $METRICS_CSV"

if [[ "$RUN_CHECK" -eq 1 ]]; then
    if [[ ! -x "$OUT_DIR/${STEM}.none" ]]; then
        echo "[ERROR] --run-check requires 'none' in --modes" >&2
        exit 1
    fi
    BASE_OUT="$OUT_DIR/${STEM}.none.out"
    "$OUT_DIR/${STEM}.none" >"$BASE_OUT"
    echo "=== Runtime Correctness Check ==="
    for mode in "${MODES[@]}"; do
        if [[ "$mode" == "none" ]]; then
            continue
        fi
        MODE_OUT="$OUT_DIR/${STEM}.${mode}.out"
        "$OUT_DIR/${STEM}.${mode}" >"$MODE_OUT"
        diff -u "$BASE_OUT" "$MODE_OUT"
        echo "[PASS - Correctness] $mode"
    done
fi
