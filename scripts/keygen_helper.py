#!/usr/bin/env python3
"""Keygen & native differential-test helper for the 7-challenge corpus."""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

# Deterministic non-trivial test secrets kept outside corpus/*.c so challenge sources contain no secrets.
DEFAULT_SECRETS: dict[str, bytes] = {
    "a1_arx32": bytes.fromhex("13579bdf2468ace0fedcba9876543210"),
    "a2_arx64": bytes.fromhex("0123456789abcdef1122334455667788"),
    "b1_staged32": bytes.fromhex("a1b2c3d4e5f60718293a4b5c"),
    "b2_staged64": bytes.fromhex(
        "0f1e2d3c4b5a69788796a5b4c3d2e1f0102030405060708090a0b0c0d0e0f001"
    ),
    "c1_feistel64": bytes.fromhex("deadbeefcafebabe"),
    "d1_ctrl32": bytes.fromhex("31415926535897932384626433832795"),
    "e1_sum32": bytes.fromhex("00112233445566778899aabbccddeeff"),
}

MODES = ("none", "mba-linear", "mba-opaque", "mba-poly", "mba-combined")


def run_keygen(src: Path, rounds: int, secret: bytes) -> str:
    with tempfile.TemporaryDirectory(prefix="keygen_") as tmp:
        exe = Path(tmp) / "keygen"
        subprocess.run(
            ["clang-18", "-O2", "-DKEYGEN", f"-DROUNDS={rounds}", str(src), "-o", str(exe)],
            check=True,
        )
        res = subprocess.run([str(exe)], input=secret, capture_output=True, check=True)
        return res.stdout.decode("utf-8").strip()


def make_invalid_inputs(secret: bytes) -> list[bytes]:
    all_zero = bytes(len(secret))
    flipped = bytes([secret[0] ^ 0x01]) + secret[1:]
    inverted = bytes(b ^ 0xFF for b in secret)
    candidates = [all_zero, flipped, inverted]
    return [c for c in candidates if c != secret][:2]


def run_diff_test(build_dir: Path, stem: str, secret: bytes) -> None:
    probes = [("valid", secret, 0)]
    for idx, bad in enumerate(make_invalid_inputs(secret), start=1):
        probes.append((f"invalid_{idx}", bad, 1))
    probes.append(("short_read", secret[:-1], 2))

    for mode in MODES:
        exe = build_dir / f"{stem}.{mode}"
        if not exe.exists():
            raise FileNotFoundError(f"Missing binary: {exe}")
        for label, payload, expected_rc in probes:
            res = subprocess.run([str(exe)], check=False, input=payload, capture_output=True)
            if res.returncode != expected_rc:
                raise AssertionError(
                    f"[{stem}.{mode}] probe={label}: expected rc={expected_rc}, got {res.returncode}"
                )
    print(f"[PASS - DiffTest] {stem}: all {len(MODES)} modes x {len(probes)} probes matched")


def main() -> int:
    parser = argparse.ArgumentParser(description="Corpus keygen & native differential tester")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_gen = sub.add_parser("keygen", help="Generate static const C constants for challenges")
    p_gen.add_argument("challenges", nargs="*", help="Paths to corpus/*.c (default: all in corpus/)")
    p_gen.add_argument("--rounds", type=int, default=4)
    p_gen.add_argument("--input-hex", default="", help="Override secret bytes as hex (single file)")

    p_diff = sub.add_parser("diff-test", help="Run native differential tests across all 5 modes")
    p_diff.add_argument("build_root", help="Directory containing <stem>/<stem>.<mode> binaries")
    p_diff.add_argument("stems", nargs="*", help="Challenge stems (default: all 7)")

    args = parser.parse_args()
    repo_root = Path(__file__).resolve().parent.parent

    if args.cmd == "keygen":
        paths = (
            [Path(p) for p in args.challenges]
            if args.challenges
            else sorted((repo_root / "corpus").glob("*.c"))
        )
        if args.input_hex and len(paths) != 1:
            print("[ERROR] --input-hex requires exactly 1 source file", file=sys.stderr)
            return 1
        for src in paths:
            stem = src.stem
            secret = (
                bytes.fromhex(args.input_hex)
                if args.input_hex
                else DEFAULT_SECRETS[stem]
            )
            out = run_keygen(src, args.rounds, secret)
            print(f"=== {stem} (ROUNDS={args.rounds}) ===")
            print(out)
        return 0

    if args.cmd == "diff-test":
        build_root = Path(args.build_root)
        stems = args.stems if args.stems else list(DEFAULT_SECRETS.keys())
        for stem in stems:
            sub_dir = build_root / stem if (build_root / stem).is_dir() else build_root
            run_diff_test(sub_dir, stem, DEFAULT_SECRETS[stem])
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
