#!/usr/bin/env python3
"""Calibrate ROUNDS for a corpus challenge on the 'none' baseline via angr."""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

INPUT_LENGTHS: dict[str, int] = {
    "a1_arx32": 16,
    "a2_arx64": 16,
    "b1_staged32": 12,
    "b2_staged64": 32,
    "c1_feistel64": 8,
    "d1_ctrl32": 16,
    "e1_sum32": 16,
}


def patch_constants(src_text: str, const_block: str, common_h: Path) -> str:
    patched = src_text.replace('#include "common.h"', f'#include "{common_h}"', 1)
    m = re.search(r"(#else\n)(.*?)(\n+__attribute__\(\(noinline\)\))", patched, flags=re.DOTALL)
    if not m:
        raise ValueError("Could not locate #else ... __attribute__((noinline)) constant block")
    return patched[: m.start(2)] + const_block.strip() + patched[m.end(2) :]


def probe_rounds(
    repo_root: Path, src_path: Path, rounds: int, input_len: int, timeout: float
) -> dict[str, str]:
    stem = src_path.stem
    common_h = repo_root / "corpus" / "common.h"

    kg = subprocess.run(
        ["python3", str(repo_root / "scripts" / "keygen_helper.py"), "keygen", str(src_path), "--rounds", str(rounds)],
        capture_output=True,
        text=True,
        check=True,
    )
    const_lines = [ln for ln in kg.stdout.splitlines() if ln.startswith("static const ")]
    if not const_lines:
        raise RuntimeError(f"Keygen returned no constants for {stem} ROUNDS={rounds}")
    const_block = "\n".join(const_lines)

    with tempfile.TemporaryDirectory(prefix=f"cal_{stem}_r{rounds}_") as tmp:
        tmp_dir = Path(tmp)
        tmp_src = tmp_dir / f"{stem}.c"
        tmp_src.write_text(patch_constants(src_path.read_text(), const_block, common_h))

        build_dir = tmp_dir / "build"
        subprocess.run(
            [
                str(repo_root / "scripts" / "build_pipeline.sh"),
                str(tmp_src),
                str(build_dir),
                "--modes",
                "none",
                "--cflags",
                f"-DROUNDS={rounds}",
            ],
            capture_output=True,
            text=True,
            check=True,
        )

        bin_path = build_dir / f"{stem}.none"
        try:
            gate = subprocess.run(
                [
                    str(repo_root / ".venv" / "bin" / "python"),
                    str(repo_root / "scripts" / "gate_a1_fork.py"),
                    str(bin_path),
                    "--input-len",
                    str(input_len),
                    "--timeout",
                    str(timeout),
                    "--verify-native",
                ],
                check=False,
                capture_output=True,
                text=True,
                timeout=timeout + 2.0,
            )
        except subprocess.TimeoutExpired:
            return {
                "stem": stem,
                "rounds": str(rounds),
                "rc": "124",
                "steps": "?",
                "loop_total": f">{timeout:.1f}",
                "timed_out": "True",
                "returned": "?",
                "max_step": "?",
                "eval_dt": "?",
                "native_rc": "?",
            }
        out = gate.stdout + "\n" + gate.stderr
        summary_m = re.search(
            r"\[SUMMARY\] steps=(\d+) loop_total=([0-9.]+)s timed_out=(\w+) returned=(\d+)",
            out,
        )
        spike_m = re.search(r"\[SPIKE\] max_step=(\d+) dt=([0-9.]+)s", out)
        eval_m = re.search(r"\[SOLVED\] eval_dt=([0-9.]+)s", out)
        native_m = re.search(r"\[NATIVE\] returncode=(\d+)", out)

        return {
            "stem": stem,
            "rounds": str(rounds),
            "rc": str(gate.returncode),
            "steps": summary_m.group(1) if summary_m else "?",
            "loop_total": summary_m.group(2) if summary_m else "?",
            "timed_out": summary_m.group(3) if summary_m else "?",
            "returned": summary_m.group(4) if summary_m else "?",
            "max_step": spike_m.group(2) if spike_m else "?",
            "eval_dt": eval_m.group(1) if eval_m else "?",
            "native_rc": native_m.group(1) if native_m else "?",
        }


def main() -> int:
    parser = argparse.ArgumentParser(description="Probe angr baseline timing across ROUNDS")
    parser.add_argument("challenge", help="Path to corpus/<stem>.c")
    parser.add_argument("--rounds", required=True, help="Comma-separated ROUNDS values to probe")
    parser.add_argument("--timeout", type=float, default=20.0, help="angr timeout per probe (s)")
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parent.parent
    src_path = Path(args.challenge).resolve()
    stem = src_path.stem
    if stem not in INPUT_LENGTHS:
        print(f"[ERROR] Unknown challenge stem '{stem}'", file=sys.stderr)
        return 1

    input_len = INPUT_LENGTHS[stem]
    for r_str in [x.strip() for x in args.rounds.split(",") if x.strip()]:
        res = probe_rounds(repo_root, src_path, int(r_str), input_len, args.timeout)
        print(
            f"{res['stem']:<13} R={res['rounds']:>2} | "
            f"loop={res['loop_total']:>7}s max_step={res['max_step']:>7}s eval={res['eval_dt']:>7}s | "
            f"steps={res['steps']:>3} ret={res['returned']:>2} to={res['timed_out']:<5} native_rc={res['native_rc']}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
