"""Measure direct un-simplified Z3 solving time on Bloatware condition subsets."""

from __future__ import annotations

import argparse
import ast
import csv
import json
import resource
import subprocess
import sys
import time
from pathlib import Path

import z3

BASE_DIR = Path(__file__).resolve().parent
OUT_DIR = BASE_DIR / "out"
SUBSET_SIZES = [5, 10, 20, 50, 100, 200]
DEFAULT_TIMEOUT_S = 60.0


def ast_to_z3_bv64(node: ast.AST, bv_vars: dict[int, z3.BitVecRef]) -> z3.BitVecRef:
    """Compile normalized AST into Z3 BitVec(64) matching JS SRem and bitwise behavior."""
    if isinstance(node, ast.Constant):
        return z3.BitVecVal(int(node.value), 64)  # pyright: ignore
    if isinstance(node, ast.Name):
        return bv_vars[int(node.id[1:])]
    if isinstance(node, ast.UnaryOp):
        operand = ast_to_z3_bv64(node.operand, bv_vars)
        if isinstance(node.op, ast.USub):
            return -operand
        if isinstance(node.op, ast.UAdd):
            return operand
        if isinstance(node.op, ast.Invert):
            return ~operand
        raise ValueError(f"Unsupported unary op: {node.op}")
    if isinstance(node, ast.BinOp):
        lhs = ast_to_z3_bv64(node.left, bv_vars)
        rhs = ast_to_z3_bv64(node.right, bv_vars)
        if isinstance(node.op, ast.Add):
            return lhs + rhs
        if isinstance(node.op, ast.Sub):
            return lhs - rhs
        if isinstance(node.op, ast.Mult):
            return lhs * rhs
        if isinstance(node.op, ast.Mod):
            return z3.SRem(lhs, rhs)
        if isinstance(node.op, ast.BitAnd):
            return lhs & rhs
        if isinstance(node.op, ast.BitOr):
            return lhs | rhs
        if isinstance(node.op, ast.BitXor):
            return lhs ^ rhs
        raise ValueError(f"Unsupported binary op: {node.op}")
    raise ValueError(f"Unsupported AST node: {type(node).__name__}")


def run_single_worker(subset_n: int, verify_flag: bool) -> dict:
    conds = json.loads((OUT_DIR / "conditions.json").read_text(encoding="utf-8"))[:subset_n]
    t0 = time.perf_counter()

    bv_vars: dict[int, z3.BitVecRef] = {}
    for rec in conds:
        for comp in rec["lhs_components"] + rec["rhs_components"]:
            for vid in comp["vars"]:
                if vid not in bv_vars:
                    bv_vars[vid] = z3.BitVec(f"x{vid}", 64)

    solver = z3.Solver()
    for vid, bv in bv_vars.items():
        if vid == 1949:
            solver.add(bv == 431)
        else:
            solver.add(z3.UGE(bv, 32), z3.ULE(bv, 126))

    if verify_flag:
        flag_text = (OUT_DIR / "flag.txt").read_text(encoding="utf-8").rstrip("\n")
        for vid, bv in bv_vars.items():
            if vid < 1949:
                solver.add(bv == ord(flag_text[vid]))

    for rec in conds:
        lhs_sum = z3.BitVecVal(0, 64)
        for comp in rec["lhs_components"]:
            lhs_sum = lhs_sum + ast_to_z3_bv64(ast.parse(comp["expr"], mode="eval").body, bv_vars)
        rhs_sum = z3.BitVecVal(0, 64)
        for comp in rec["rhs_components"]:
            rhs_sum = rhs_sum + ast_to_z3_bv64(ast.parse(comp["expr"], mode="eval").body, bv_vars)
        solver.add(lhs_sum == rhs_sum)

    build_time = time.perf_counter() - t0
    t_solve0 = time.perf_counter()
    res = solver.check()
    solve_time = time.perf_counter() - t_solve0
    total_time = time.perf_counter() - t0
    rss_kib = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss

    return {
        "n_conds": subset_n,
        "n_vars": len(bv_vars),
        "status": str(res),
        "build_time_s": round(build_time, 4),
        "solve_time_s": round(solve_time, 4),
        "total_time_s": round(total_time, 4),
        "peak_rss_mib": round(rss_kib / 1024.0, 1),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker-n", type=int, default=None)
    parser.add_argument("--verify-flag", action="store_true")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT_S)
    args = parser.parse_args()

    if args.worker_n is not None:
        print(json.dumps(run_single_worker(args.worker_n, args.verify_flag)))
        return

    # Sanity-check encoding against the true recovered flag on n=50 first.
    if (OUT_DIR / "flag.txt").is_file():
        chk = subprocess.run(
            [sys.executable, __file__, "--worker-n", "50", "--verify-flag"],
            capture_output=True,
            text=True,
            timeout=args.timeout,
            check=True,
        )
        sanity = json.loads(chk.stdout.strip())
        if sanity["status"] != "sat":
            raise RuntimeError(f"Flag encoding sanity check failed: {sanity}")
        print(
            f"Encoding sanity check (n=50 with recovered flag): "
            f"status={sanity['status']} in {sanity['total_time_s']:.3f}s"
        )

    rows: list[dict] = []
    for n in SUBSET_SIZES:
        t0 = time.perf_counter()
        try:
            proc = subprocess.run(
                [sys.executable, __file__, "--worker-n", str(n)],
                capture_output=True,
                text=True,
                timeout=args.timeout,
                check=True,
            )
            row = json.loads(proc.stdout.strip())
        except subprocess.TimeoutExpired:
            elapsed = time.perf_counter() - t0
            row = {
                "n_conds": n,
                "n_vars": "-",
                "status": "timeout",
                "build_time_s": "-",
                "solve_time_s": f">={args.timeout:.1f}",
                "total_time_s": f">={elapsed:.1f}",
                "peak_rss_mib": "-",
            }
        rows.append(row)
        print(
            f"  n={row['n_conds']:>3} | status={row['status']:<7} | "
            f"build={row['build_time_s']}s | solve={row['solve_time_s']}s | "
            f"total={row['total_time_s']}s | rss={row['peak_rss_mib']} MiB"
        )

    csv_path = OUT_DIR / "z3_blowup.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Saved subset benchmark table to {csv_path}")


if __name__ == "__main__":
    main()
