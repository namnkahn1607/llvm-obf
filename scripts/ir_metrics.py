#!/usr/bin/env python3
"""Parse LLVM 18 textual IR (.ll) for exact per-function and module-wide structural metrics."""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass

DEFINE_RE = re.compile(r'^define\b.*@(?:"([^"]+)"|([^\s(]+))\(')
LABEL_RE = re.compile(r"^[^ \t;!{}][^:]*:")
ADD32_64_RE = re.compile(r"=\s+add\s+(?:nuw\s+|nsw\s+)*i(?:32|64)\b")
INVOKE_RE = re.compile(r"^(?:%[^\s=]+\s*=\s*)?invoke\b")
CALLBR_RE = re.compile(r"^(?:%[^\s=]+\s*=\s*)?callbr\b")
CATCHSWITCH_RE = re.compile(r"^(?:%[^\s=]+\s*=\s*)?catchswitch\b")

TERMINATOR_PREFIXES = (
    "ret ",
    "ret\t",
    "br ",
    "switch ",
    "indirectbr ",
    "resume ",
    "unreachable",
    "catchret ",
    "cleanupret ",
)


@dataclass
class FuncMetrics:
    ir_insns: int = 0
    bb_count: int = 0
    cfg_edges: int = 0
    add32_64: int = 0


def is_terminator(stmt: str) -> bool:
    if stmt == "ret" or stmt.startswith(TERMINATOR_PREFIXES):
        return True
    return bool(INVOKE_RE.match(stmt) or CALLBR_RE.match(stmt) or CATCHSWITCH_RE.match(stmt))


def parse_ll_metrics(path: str) -> dict[str, FuncMetrics]:
    funcs: dict[str, FuncMetrics] = {}
    cur_name: str | None = None
    cur: FuncMetrics | None = None
    saw_first_body_line = False
    in_switch = False
    in_indirectbr = False

    with open(path, "r", encoding="utf-8") as fh:
        for raw_line in fh:
            line = raw_line.rstrip("\r\n")

            if cur is None:
                m = DEFINE_RE.match(line)
                if m and line.rstrip().endswith("{"):
                    cur_name = m.group(1) or m.group(2)
                    cur = FuncMetrics()
                    saw_first_body_line = False
                    in_switch = False
                    in_indirectbr = False
                continue

            stripped = line.strip()
            if not stripped or stripped.startswith(";"):
                continue

            if stripped == "}":
                assert cur_name is not None
                funcs[cur_name] = cur
                cur_name = None
                cur = None
                continue

            if in_switch:
                if stripped == "]":
                    in_switch = False
                elif "label " in stripped:
                    cur.cfg_edges += 1
                continue

            if in_indirectbr:
                cur.cfg_edges += len(re.findall(r"\blabel\s+%", stripped))
                if "]" in stripped:
                    in_indirectbr = False
                continue

            if LABEL_RE.match(line):
                cur.bb_count += 1
                saw_first_body_line = True
                continue

            if not saw_first_body_line:
                cur.bb_count += 1
                saw_first_body_line = True

            # Strip trailing inline comments for accurate opcode/terminator detection.
            stmt = stripped.split(";", 1)[0].strip()

            if stmt.startswith("switch "):
                cur.cfg_edges += 1  # default target
                if "[" in stmt and not stmt.endswith("]"):
                    in_switch = True
                continue

            if stmt.startswith("indirectbr "):
                if "[" in stmt:
                    tail = stmt.split("[", 1)[1]
                    cur.cfg_edges += len(re.findall(r"\blabel\s+%", tail))
                    if "]" not in tail:
                        in_indirectbr = True
                continue

            if stmt.startswith("br "):
                if re.match(r"^br\s+label\b", stmt):
                    cur.cfg_edges += 1
                elif re.match(r"^br\s+i1\b", stmt):
                    cur.cfg_edges += 2
                else:
                    raise ValueError(f"Unrecognized br form in {cur_name}: {stmt}")
                continue

            if INVOKE_RE.match(stmt):
                cur.cfg_edges += 2
                continue

            if is_terminator(stmt):
                # ret, unreachable, resume, catchret, cleanupret add 0 CFG edges.
                continue

            cur.ir_insns += 1
            if ADD32_64_RE.search(stmt):
                cur.add32_64 += 1

    return funcs


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract exact IR metrics from LLVM .ll file")
    parser.add_argument("ll_file", help="Path to textual LLVM IR (.ll)")
    parser.add_argument("--fn", default="", help="Comma-separated function names to report")
    args = parser.parse_args()

    funcs = parse_ll_metrics(args.ll_file)
    total = FuncMetrics(
        ir_insns=sum(m.ir_insns for m in funcs.values()),
        bb_count=sum(m.bb_count for m in funcs.values()),
        cfg_edges=sum(m.cfg_edges for m in funcs.values()),
        add32_64=sum(m.add32_64 for m in funcs.values()),
    )

    print(f"module\t{total.ir_insns}\t{total.bb_count}\t{total.cfg_edges}\t{total.add32_64}")
    if args.fn:
        for fn in [name.strip() for name in args.fn.split(",") if name.strip()]:
            if fn not in funcs:
                print(f"[ERROR] Function '{fn}' not found in {args.ll_file}", file=sys.stderr)
                return 1
            m = funcs[fn]
            print(f"{fn}\t{m.ir_insns}\t{m.bb_count}\t{m.cfg_edges}\t{m.add32_64}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
