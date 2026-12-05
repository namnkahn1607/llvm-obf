#!/usr/bin/env python3
"""Build all 35 corpus binaries and collect Claim A IR/size and native runtime overhead CSVs."""

from __future__ import annotations

import csv
import os
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

from keygen_helper import DEFAULT_SECRETS, MODES

CHALLENGES = [
    "a1_arx32",
    "a2_arx64",
    "b1_staged32",
    "b2_staged64",
    "c1_feistel64",
    "d1_ctrl32",
    "e1_sum32",
]

BENCH_ITERS = {
    "a1_arx32": 5_000_000,
    "a2_arx64": 5_000_000,
    "b1_staged32": 200_000,
    "b2_staged64": 200_000,
    "c1_feistel64": 5_000_000,
    "d1_ctrl32": 5_000_000,
    "e1_sum32": 5_000_000,
}
BATCHES = 5


def read_symbol_size(obj_path: Path, symbol_name: str) -> int:
    out = subprocess.check_output(["readelf", "-sW", str(obj_path)], text=True)
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 8 and parts[-1] == symbol_name:
            return int(parts[2], 0)
    raise RuntimeError(f"Symbol '{symbol_name}' not found in {obj_path}")


def measure_runtime(
    repo_root: Path, obj_path: Path, secret_hex: str, iters: int, batches: int
) -> list[float]:
    driver_c = repo_root / "scripts" / "bench_check_driver.c"
    with tempfile.TemporaryDirectory(prefix="bench_chk_") as tmp:
        td = Path(tmp)
        redef_o = td / "redef.o"
        bench_bin = td / "bench"
        subprocess.run(
            ["objcopy", "--redefine-sym", "main=challenge_main", str(obj_path), str(redef_o)],
            check=True,
        )
        subprocess.run(
            ["clang-18", "-O2", "-Wall", "-Wextra", str(driver_c), str(redef_o), "-o", str(bench_bin)],
            check=True,
        )
        res = subprocess.run(
            [str(bench_bin), secret_hex, str(iters), str(batches)],
            capture_output=True,
            text=True,
            check=True,
        )
        vals = [float(ln.strip()) for ln in res.stdout.splitlines() if ln.strip()]
        if len(vals) != batches:
            raise RuntimeError(f"Expected {batches} runtime samples, got {len(vals)}")
        return vals


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    corpus_dir = repo_root / "corpus"
    build_root = repo_root / "build" / "corpus"
    results_dir = repo_root / "results"
    results_dir.mkdir(parents=True, exist_ok=True)

    print("[STEP 1] Building MbaPass plugin...")
    subprocess.run(["cmake", "--build", str(repo_root / "build")], check=True)

    print("[STEP 2] Building all 35 corpus binaries via build_pipeline.sh...")
    for stem in CHALLENGES:
        src = corpus_dir / f"{stem}.c"
        out_dir = build_root / stem
        subprocess.run(
            [
                str(repo_root / "scripts" / "build_pipeline.sh"),
                str(src),
                str(out_dir),
                "--verify-fn",
                "check",
            ],
            check=True,
        )

    print("[STEP 3] Running native differential tests across all 35 binaries...")
    subprocess.run(
        [sys.executable, str(repo_root / "scripts" / "keygen_helper.py"), "diff-test", str(build_root)],
        check=True,
    )

    print("[STEP 4] Collecting Claim A & code-size metrics...")
    claim_a_rows: list[dict[str, object]] = []
    for stem in CHALLENGES:
        out_dir = build_root / stem
        with open(out_dir / f"{stem}.metrics.csv", "r", encoding="utf-8") as fh:
            raw_rows = list(csv.DictReader(fh))

        by_scope_mode = {(r["scope"], r["mode"]): r for r in raw_rows}
        check_bytes_by_mode = {
            m: read_symbol_size(out_dir / f"{stem}.{m}.o", "check") for m in MODES
        }
        elf_bytes_by_mode = {m: os.path.getsize(out_dir / f"{stem}.{m}") for m in MODES}

        for scope in ("module", "check"):
            base = by_scope_mode[(scope, "none")]
            base_ir = int(base["ir_insns"])
            base_bb = int(base["bb_count"])
            base_edges = int(base["cfg_edges"])
            base_asm = int(base["asm_insns"]) if base["asm_insns"] else None
            base_chk_b = check_bytes_by_mode["none"]
            base_txt_b = int(base["text_bytes"])
            base_elf_b = elf_bytes_by_mode["none"]

            for mode in MODES:
                r = by_scope_mode[(scope, mode)]
                ir_insns = int(r["ir_insns"])
                bb_count = int(r["bb_count"])
                cfg_edges = int(r["cfg_edges"])
                bb_delta = bb_count - base_bb
                cfg_edges_delta = cfg_edges - base_edges
                assert bb_delta == 0 and cfg_edges_delta == 0, (
                    f"CFG invariance failed for {stem} {scope} {mode}"
                )

                asm_insns = int(r["asm_insns"]) if r["asm_insns"] else ""
                asm_ratio = (
                    f"{int(r['asm_insns']) / base_asm:.3f}"
                    if (r["asm_insns"] and base_asm)
                    else ""
                )
                chk_b = check_bytes_by_mode[mode] if scope == "check" else ""
                chk_ratio = (
                    f"{check_bytes_by_mode[mode] / base_chk_b:.3f}"
                    if scope == "check"
                    else ""
                )
                txt_b = int(r["text_bytes"])
                elf_b = elf_bytes_by_mode[mode]

                claim_a_rows.append(
                    {
                        "challenge": stem,
                        "scope": scope,
                        "mode": mode,
                        "ir_insns": ir_insns,
                        "ir_insns_delta": int(r["ir_insns_delta"]),
                        "ir_insns_ratio": f"{ir_insns / base_ir:.3f}",
                        "bb_count": bb_count,
                        "bb_delta": bb_delta,
                        "cfg_edges": cfg_edges,
                        "cfg_edges_delta": cfg_edges_delta,
                        "add32_64": int(r["add32_64"]),
                        "asm_insns": asm_insns,
                        "asm_insns_ratio": asm_ratio,
                        "check_bytes": chk_b,
                        "check_bytes_ratio": chk_ratio,
                        "obj_text_bytes": txt_b,
                        "obj_text_ratio": f"{txt_b / base_txt_b:.3f}",
                        "elf_bytes": elf_b,
                        "elf_bytes_ratio": f"{elf_b / base_elf_b:.3f}",
                    }
                )

    claim_a_csv = results_dir / "claim_a_metrics.csv"
    claim_a_fields = [
        "challenge",
        "scope",
        "mode",
        "ir_insns",
        "ir_insns_delta",
        "ir_insns_ratio",
        "bb_count",
        "bb_delta",
        "cfg_edges",
        "cfg_edges_delta",
        "add32_64",
        "asm_insns",
        "asm_insns_ratio",
        "check_bytes",
        "check_bytes_ratio",
        "obj_text_bytes",
        "obj_text_ratio",
        "elf_bytes",
        "elf_bytes_ratio",
    ]
    with open(claim_a_csv, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=claim_a_fields)
        writer.writeheader()
        writer.writerows(claim_a_rows)
    print(f"[INFO] Wrote {claim_a_csv} ({len(claim_a_rows)} rows)")

    print("[STEP 5] Measuring native runtime overhead of check()...")
    rt_rows: list[dict[str, object]] = []
    for stem in CHALLENGES:
        iters = BENCH_ITERS[stem]
        secret_hex = DEFAULT_SECRETS[stem].hex()
        out_dir = build_root / stem
        medians: dict[str, float] = {}
        samples_by_mode: dict[str, list[float]] = {}

        for mode in MODES:
            obj_path = out_dir / f"{stem}.{mode}.o"
            samples = measure_runtime(repo_root, obj_path, secret_hex, iters, BATCHES)
            samples_by_mode[mode] = samples
            medians[mode] = statistics.median(samples)

        base_med = medians["none"]
        for mode in MODES:
            s_sorted = sorted(samples_by_mode[mode])
            med = medians[mode]
            iqr = s_sorted[3] - s_sorted[1]
            rt_rows.append(
                {
                    "challenge": stem,
                    "mode": mode,
                    "iters": iters,
                    "batches": BATCHES,
                    "median_ns": f"{med:.3f}",
                    "min_ns": f"{s_sorted[0]:.3f}",
                    "max_ns": f"{s_sorted[-1]:.3f}",
                    "iqr_ns": f"{iqr:.3f}",
                    "overhead_ratio": f"{med / base_med:.3f}",
                }
            )

    rt_csv = results_dir / "runtime_overhead.csv"
    rt_fields = [
        "challenge",
        "mode",
        "iters",
        "batches",
        "median_ns",
        "min_ns",
        "max_ns",
        "iqr_ns",
        "overhead_ratio",
    ]
    with open(rt_csv, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=rt_fields)
        writer.writeheader()
        writer.writerows(rt_rows)
    print(f"[INFO] Wrote {rt_csv} ({len(rt_rows)} rows)")

    print("\n=== Claim A & Size Summary (scope=check) ===")
    print(
        f"{'Challenge':<13} {'Mode':<13} {'IR':>4} {'IR_x':>6} {'BB':>3} {'Edg':>4} "
        f"{'Asm':>4} {'ChkB':>5} {'Chk_x':>6} {'TextB':>5}"
    )
    for r in claim_a_rows:
        if r["scope"] != "check":
            continue
        print(
            f"{r['challenge']:<13} {r['mode']:<13} {r['ir_insns']:>4} {r['ir_insns_ratio']:>6} "
            f"{r['bb_count']:>3} {r['cfg_edges']:>4} {r['asm_insns']:>4} "
            f"{r['check_bytes']:>5} {r['check_bytes_ratio']:>6} {r['obj_text_bytes']:>5}"
        )

    print("\n=== Native Runtime Overhead Summary ===")
    print(
        f"{'Challenge':<13} {'Mode':<13} {'Iters':>9} {'Med(ns)':>9} {'IQR(ns)':>9} {'Ratio':>7}"
    )
    for r in rt_rows:
        print(
            f"{r['challenge']:<13} {r['mode']:<13} {r['iters']:>9} "
            f"{r['median_ns']:>9} {r['iqr_ns']:>9} {r['overhead_ratio']:>7}"
        )

    return 0


if __name__ == "__main__":
    sys.exit(main())
