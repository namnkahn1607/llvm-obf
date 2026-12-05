#!/usr/bin/env python3
"""Run isolated per-(challenge, mode, rep) angr experiments and log summary + step traces."""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import signal
import statistics
import subprocess
import sys
import time
from pathlib import Path

from calibrate_challenge import INPUT_LENGTHS
from keygen_helper import MODES

CHALLENGES = list(INPUT_LENGTHS.keys())

CSV_FIELDS = [
    "challenge",
    "mode",
    "rep",
    "pid",
    "timeout_s",
    "status",
    "steps_completed",
    "load_s",
    "loop_total_s",
    "wall_total_s",
    "max_step_s",
    "mean_step_s",
    "median_step_s",
    "eval_dt_s",
    "max_active",
    "final_active",
    "final_returned",
    "final_deadended",
    "final_errored",
    "peak_rss_kb",
    "native_verified",
    "sol_hex",
]


def read_proc_vmhwm_kb(pid: int) -> int:
    try:
        text = Path(f"/proc/{pid}/status").read_text(encoding="utf-8")
    except OSError:
        return 0
    m = re.search(r"^VmHWM:\s+(\d+)\s+kB", text, flags=re.MULTILINE)
    return int(m.group(1)) if m else 0


def parse_step_log(step_log: Path) -> dict[str, object]:
    step_dts: list[float] = []
    max_active = 0
    last_step: dict[str, object] | None = None
    load_s = 0.0
    timeout_rss = 0
    timeout_elapsed = 0.0

    if not step_log.exists():
        return {
            "steps_completed": 0,
            "max_step_s": 0.0,
            "mean_step_s": 0.0,
            "median_step_s": 0.0,
            "max_active": 0,
            "final_active": 0,
            "final_returned": 0,
            "final_deadended": 0,
            "final_errored": 0,
            "load_s": 0.0,
            "timeout_rss": 0,
            "timeout_elapsed": 0.0,
        }

    with open(step_log, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            ev = json.loads(line)
            kind = ev.get("event")
            if kind == "loop_start":
                load_s = float(ev.get("load_s", 0.0))
            elif kind == "step":
                dt = float(ev["step_duration_s"])
                step_dts.append(dt)
                max_active = max(max_active, int(ev["active"]))
                last_step = ev
            elif kind == "timeout":
                timeout_rss = int(ev.get("peak_rss_kb", 0))
                timeout_elapsed = float(ev.get("elapsed_s", 0.0))

    return {
        "steps_completed": len(step_dts),
        "max_step_s": max(step_dts) if step_dts else 0.0,
        "mean_step_s": statistics.mean(step_dts) if step_dts else 0.0,
        "median_step_s": statistics.median(step_dts) if step_dts else 0.0,
        "max_active": max_active,
        "final_active": int(last_step["active"]) if last_step else 0,  # pyright: ignore 
        "final_returned": int(last_step["returned"]) if last_step else 0,  # pyright: ignore
        "final_deadended": int(last_step["deadended"]) if last_step else 0,  # pyright: ignore
        "final_errored": int(last_step["errored"]) if last_step else 0,  # pyright: ignore
        "load_s": load_s,
        "timeout_rss": timeout_rss,
        "timeout_elapsed": timeout_elapsed,
    }


def load_completed_keys(out_csv: Path) -> set[tuple[str, str, int]]:
    if not out_csv.exists():
        return set()
    done: set[tuple[str, str, int]] = set()
    with open(out_csv, "r", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            done.add((row["challenge"], row["mode"], int(row["rep"])))
    return done


def run_single(
    repo_root: Path,
    worker_py: Path,
    python_exe: Path,
    bin_path: Path,
    stem: str,
    mode: str,
    rep: int,
    input_len: int,
    timeout_s: float,
    step_log: Path,
    summary_path: Path,
) -> dict[str, object]:
    if summary_path.exists():
        summary_path.unlink()
    if step_log.exists():
        step_log.unlink()

    cmd = [
        str(python_exe),
        str(worker_py),
        str(bin_path),
        "--input-len",
        str(input_len),
        "--timeout",
        str(timeout_s),
        "--step-log",
        str(step_log),
        "--summary-out",
        str(summary_path),
    ]

    t0 = time.perf_counter()
    proc = subprocess.Popen(
        cmd,
        cwd=str(repo_root),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    pid = proc.pid
    hard_timeout = timeout_s + 2.5
    killed_hard = False
    backup_rss_kb = 0

    try:
        _stdout, stderr_txt = proc.communicate(timeout=hard_timeout)
    except subprocess.TimeoutExpired:
        killed_hard = True
        backup_rss_kb = read_proc_vmhwm_kb(pid)
        try:
            os.killpg(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        _stdout, stderr_txt = proc.communicate()

    wall_total_s = time.perf_counter() - t0
    step_stats = parse_step_log(step_log)

    summary: dict[str, object] = {}
    if summary_path.exists():
        summary = json.loads(summary_path.read_text(encoding="utf-8"))

    if killed_hard:
        status = "timeout"
    elif summary:
        status = str(summary.get("status", "error"))
    elif proc.returncode == 124:
        status = "timeout"
    else:
        status = "error"

    if status == "error" and stderr_txt.strip():
        print(f"[WARN] {stem}.{mode} rep={rep} stderr:\n{stderr_txt.strip()}", file=sys.stderr)

    sol_hex = str(summary.get("sol_hex", "")) if summary else ""
    native_verified = False
    if status == "solved" and sol_hex:
        chk = subprocess.run([str(bin_path)], check=False, input=bytes.fromhex(sol_hex), capture_output=True)
        native_verified = chk.returncode == 0
        if not native_verified:
            status = "invalid_solution"

    peak_rss_kb = int(summary.get("peak_rss_kb", 0)) if summary else 0  # pyright: ignore
    if peak_rss_kb == 0:
        peak_rss_kb = int(step_stats["timeout_rss"]) or backup_rss_kb  # pyright: ignore

    load_s = float(summary.get("load_s", step_stats["load_s"])) if summary else float(step_stats["load_s"])  # pyright: ignore
    loop_total_s = (
        float(summary.get("loop_total_s", 0.0))  # pyright: ignore
        if summary
        else (float(step_stats["timeout_elapsed"]) or wall_total_s)  # pyright: ignore
    )
    eval_dt_s = float(summary.get("eval_dt_s", 0.0)) if summary else 0.0  # pyright: ignore

    return {
        "challenge": stem,
        "mode": mode,
        "rep": rep,
        "pid": pid,
        "timeout_s": f"{timeout_s:.1f}",
        "status": status,
        "steps_completed": step_stats["steps_completed"],
        "load_s": f"{load_s:.6f}",
        "loop_total_s": f"{loop_total_s:.6f}",
        "wall_total_s": f"{wall_total_s:.6f}",
        "max_step_s": f"{float(step_stats['max_step_s']):.6f}",  # pyright: ignore
        "mean_step_s": f"{float(step_stats['mean_step_s']):.6f}",  # pyright: ignore
        "median_step_s": f"{float(step_stats['median_step_s']):.6f}",  # pyright: ignore
        "eval_dt_s": f"{eval_dt_s:.6f}",
        "max_active": step_stats["max_active"],
        "final_active": step_stats["final_active"],
        "final_returned": step_stats["final_returned"],
        "final_deadended": step_stats["final_deadended"],
        "final_errored": step_stats["final_errored"],
        "peak_rss_kb": peak_rss_kb,
        "native_verified": native_verified,
        "sol_hex": sol_hex,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Orchestrate isolated angr corpus measurements")
    parser.add_argument("--build-root", default="build/corpus")
    parser.add_argument("--out-csv", default="results/angr_runs.csv")
    parser.add_argument("--steps-dir", default="results/steps")
    parser.add_argument("--challenges", default=",".join(CHALLENGES))
    parser.add_argument("--modes", default=",".join(MODES))
    parser.add_argument("--reps", type=int, default=2)
    parser.add_argument("--timeout", type=float, default=180.0)
    parser.add_argument("--resume", action="store_true", help="Skip (challenge, mode, rep) already in out-csv")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    build_root = (repo_root / args.build_root).resolve() if not Path(args.build_root).is_absolute() else Path(args.build_root)
    out_csv = (repo_root / args.out_csv).resolve() if not Path(args.out_csv).is_absolute() else Path(args.out_csv)
    steps_dir = (repo_root / args.steps_dir).resolve() if not Path(args.steps_dir).is_absolute() else Path(args.steps_dir)

    worker_py = repo_root / "scripts" / "angr_worker.py"
    python_exe = repo_root / ".venv" / "bin" / "python"

    challenges = [c.strip() for c in args.challenges.split(",") if c.strip()]
    modes = [m.strip() for m in args.modes.split(",") if m.strip()]

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    steps_dir.mkdir(parents=True, exist_ok=True)

    done_keys = load_completed_keys(out_csv) if args.resume else set()
    file_exists = out_csv.exists() and args.resume and out_csv.stat().st_size > 0

    with open(out_csv, "a" if file_exists else "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        if not file_exists:
            writer.writeheader()
            fh.flush()

        total = len(challenges) * len(modes) * args.reps
        idx = 0
        for rep in range(1, args.reps + 1):
            for stem in challenges:
                for mode in modes:
                    idx += 1
                    if (stem, mode, rep) in done_keys:
                        print(f"[{idx}/{total}] SKIP {stem} {mode} rep={rep} (already in CSV)")
                        continue

                    bin_path = build_root / stem / f"{stem}.{mode}"
                    if not bin_path.exists():
                        print(f"[ERROR] Missing binary: {bin_path}", file=sys.stderr)
                        return 1

                    step_log = steps_dir / f"{stem}.{mode}.rep{rep}.jsonl"
                    summary_path = steps_dir / f"{stem}.{mode}.rep{rep}.summary.json"
                    row = run_single(
                        repo_root=repo_root,
                        worker_py=worker_py,
                        python_exe=python_exe,
                        bin_path=bin_path,
                        stem=stem,
                        mode=mode,
                        rep=rep,
                        input_len=INPUT_LENGTHS[stem],
                        timeout_s=args.timeout,
                        step_log=step_log,
                        summary_path=summary_path,
                    )
                    writer.writerow(row)
                    fh.flush()
                    print(
                        f"[{idx}/{total}] {stem:<13} {mode:<13} rep={rep} | "
                        f"status={row['status']:<7} loop={float(row['loop_total_s']):>7.3f}s "  # pyright: ignore
                        f"max_step={float(row['max_step_s']):>7.3f}s steps={row['steps_completed']:>3} "  # pyright: ignore
                        f"rss={int(row['peak_rss_kb']):>7}KB pid={row['pid']} verify={row['native_verified']}"  # pyright: ignore
                    )

    print(f"[INFO] Completed harness run -> {out_csv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
