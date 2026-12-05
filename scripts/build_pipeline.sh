#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

usage() {
    cat <<'EOF'
Usage: build_pipeline.sh <src.c> <out_dir> [options]

Options:
  --modes <csv>       Comma-separated modes (default: none,mba-linear,mba-opaque,mba-poly,mba-combined)
  --verify-fn <csv>   Disassemble and check per-function instruction counts & distinct SHA-256 hashes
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

count_cfg_metrics() {
    awk '
        /^define[[:space:]].*\{[[:space:]]*$/ { in_fn=1; bbs++; next }
        in_fn && /^\}[[:space:]]*$/ { in_fn=0; next }
        in_fn && /^[^[:space:];!{}][^:]*:/ { bbs++ }
        in_fn && /^[[:space:]]+(br|switch)[[:space:]]/ { terms++ }
        END { printf "%d %d\n", bbs + 0, terms + 0 }
    ' "$1"
}

text_section_bytes() {
    local hex
    hex="$(objdump -h "$1" | awk '$2 == ".text" { print $3; exit }')"
    printf "%d" "0x${hex:-0}"
}

RAW_LL="$OUT_DIR/${STEM}.raw.ll"
OPT_LL="$OUT_DIR/${STEM}.opt.ll"

clang-18 -S -emit-llvm -O1 -Xclang -disable-llvm-passes "$SRC" -o "$RAW_LL"
opt-18 -passes="default<O2>" -S "$RAW_LL" -o "$OPT_LL"

read -r BASE_BBS BASE_TERMS <<<"$(count_cfg_metrics "$OPT_LL")"
echo "[CFG] baseline ($STEM.opt.ll): bbs=$BASE_BBS br_switch=$BASE_TERMS"

IFS=',' read -r -a MODES <<<"$MODES_CSV"
declare -A TEXT_BYTES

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
        read -r MODE_BBS MODE_TERMS <<<"$(count_cfg_metrics "$MODE_LL")"
        if [[ "$MODE_BBS" -ne "$BASE_BBS" || "$MODE_TERMS" -ne "$BASE_TERMS" ]]; then
            echo "[ERROR] CFG invariance violated in '$mode': bbs=$MODE_BBS (expected $BASE_BBS), br_switch=$MODE_TERMS (expected $BASE_TERMS)" >&2
            exit 1
        fi
        echo "[CFG] $mode: bbs=$MODE_BBS br_switch=$MODE_TERMS (invariant)"
    fi

    OBJ_FILE="$OUT_DIR/${STEM}.${mode}.o"
    BIN_FILE="$OUT_DIR/${STEM}.${mode}"
    llc-18 -O2 -relocation-model=pic -filetype=obj "$MODE_LL" -o "$OBJ_FILE"
    clang-18 "$OBJ_FILE" -o "$BIN_FILE"
    TEXT_BYTES["$mode"]="$(text_section_bytes "$OBJ_FILE")"
done

if [[ -n "$VERIFY_FNS_CSV" ]]; then
    IFS=',' read -r -a VERIFY_FNS <<<"$VERIFY_FNS_CSV"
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
