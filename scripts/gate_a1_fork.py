#!/usr/bin/env python3
"""A1 fork-step gate: verify step_duration spikes at the final RET_IF fork in angr."""

from __future__ import annotations

import argparse
import logging
import subprocess
import sys
import time
import warnings

import angr
from angr import claripy

warnings.filterwarnings("ignore")
logging.getLogger("angr.state_plugins.unicorn_engine").setLevel(logging.CRITICAL)


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify angr fork & step_duration spike on check()")
    parser.add_argument("binary", help="Path to compiled challenge binary")
    parser.add_argument("--input-len", type=int, default=16, help="Input buffer size in bytes")
    parser.add_argument("--timeout", type=float, default=180.0, help="Step-loop timeout in seconds")
    parser.add_argument(
        "--verify-native",
        action="store_true",
        help="Pipe recovered solution bytes to native binary and assert exit code 0",
    )
    args = parser.parse_args()

    proj = angr.Project(args.binary, auto_load_libs=False)
    sym_check = proj.loader.find_symbol("check")
    if sym_check is None:
        print("[ERROR] Symbol 'check' not found", file=sys.stderr)
        return 1
    check_addr = sym_check.rebased_addr

    sym_sink = proj.loader.find_symbol("g_sink")
    sink_addr = sym_sink.rebased_addr if sym_sink is not None else None

    ret_addr = 0x41414140
    buf_addr = 0x2000000
    buf_sym = claripy.BVS("buf", args.input_len * 8)

    state = proj.factory.call_state(
        check_addr,
        buf_addr,
        ret_addr=ret_addr,
        add_options={angr.options.ZERO_FILL_UNCONSTRAINED_MEMORY},
    )
    state.memory.store(buf_addr, buf_sym)
    if sink_addr is not None:
        state.memory.store(sink_addr, claripy.BVV(0, 32))

    simgr = proj.factory.simulation_manager(state)

    print(
        f"[INFO] binary={args.binary} check=0x{check_addr:x} "
        f"g_sink={hex(sink_addr) if sink_addr else 'None'} input_len={args.input_len}"
    )

    step_idx = 0
    timed_out = False
    t_loop_start = time.perf_counter()
    step_records: list[tuple[int, int, int, int, float, str]] = []

    while simgr.active:
        elapsed = time.perf_counter() - t_loop_start
        if elapsed >= args.timeout:
            timed_out = True
            break

        addrs_before = ",".join(hex(s.addr) for s in simgr.active[:4])
        t0 = time.perf_counter()
        simgr.step()
        dt = time.perf_counter() - t0
        step_idx += 1

        simgr.move(
            from_stash="active",
            to_stash="returned",
            filter_func=lambda s: s.addr == ret_addr,
        )
        n_act = len(simgr.active)
        n_ret = len(simgr.stashes.get("returned", []))
        n_dead = len(simgr.deadended)
        n_err = len(simgr.errored)
        step_records.append((step_idx, n_act, n_ret, n_dead + n_err, dt, addrs_before))
        print(
            f"  step={step_idx:3d} dt={dt:8.5f}s active={n_act} "
            f"returned={n_ret} dead/err={n_dead + n_err} pc=[{addrs_before}]"
        )

    loop_total = time.perf_counter() - t_loop_start
    returned = simgr.stashes.get("returned", [])

    max_step = max(step_records, key=lambda r: r[4]) if step_records else None
    print(
        f"[SUMMARY] steps={step_idx} loop_total={loop_total:.4f}s timed_out={timed_out} "
        f"returned={len(returned)} deadended={len(simgr.deadended)} errored={len(simgr.errored)}"
    )
    if max_step is not None:
        print(
            f"[SPIKE] max_step={max_step[0]} dt={max_step[4]:.5f}s "
            f"pc=[{max_step[5]}] active_after={max_step[1]} returned_after={max_step[2]}"
        )

    winners = []
    for st in returned:
        if st.solver.satisfiable(extra_constraints=[st.regs.eax == 1]):
            winners.append(st)

    if not winners:
        print("[ERROR] No returning state with eax == 1 found", file=sys.stderr)
        return 1

    win = winners[0]
    t_eval0 = time.perf_counter()
    sol = win.solver.eval(buf_sym, cast_to=bytes)
    eval_dt = time.perf_counter() - t_eval0
    print(f"[SOLVED] eval_dt={eval_dt:.5f}s sol_hex={sol.hex()}")

    if args.verify_native:
        res = subprocess.run([args.binary], check=False, input=sol, capture_output=True)
        print(f"[NATIVE] returncode={res.returncode}")
        if res.returncode != 0:
            print("[ERROR] Native binary rejected recovered solution", file=sys.stderr)
            return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
