#!/usr/bin/env python3
"""Isolated angr worker: steps check(), logs per-step latency/state counts, and measures peak RSS."""

from __future__ import annotations

import argparse
import json
import logging
import os
import resource
import sys
import threading
import time
import warnings
from pathlib import Path

import angr
from angr import claripy

warnings.filterwarnings("ignore")
logging.getLogger("angr.state_plugins.unicorn_engine").setLevel(logging.CRITICAL)
logging.getLogger("angr.calling_conventions").setLevel(logging.ERROR)


def current_peak_rss_kb() -> int:
    return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)


def main() -> int:
    parser = argparse.ArgumentParser(description="Single-run isolated angr symbolic worker")
    parser.add_argument("binary", help="Path to compiled challenge binary")
    parser.add_argument("--input-len", type=int, required=True, help="Input buffer size in bytes")
    parser.add_argument("--timeout", type=float, default=180.0, help="Solve timeout in seconds")
    parser.add_argument("--step-log", required=True, help="Output JSONL path for per-step trace")
    parser.add_argument("--summary-out", required=True, help="Output JSON path for run summary")
    args = parser.parse_args()

    step_log_path = Path(args.step_log)
    summary_path = Path(args.summary_out)
    step_log_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.parent.mkdir(parents=True, exist_ok=True)

    pid = os.getpid()
    t_load0 = time.perf_counter()
    proj = angr.Project(args.binary, auto_load_libs=False)
    sym_check = proj.loader.find_symbol("check")
    if sym_check is None:
        summary_path.write_text(
            json.dumps({"status": "error", "error": "Symbol 'check' not found", "pid": pid})
        )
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
    load_s = time.perf_counter() - t_load0

    io_lock = threading.Lock()
    snapshot: dict[str, int] = {
        "steps_completed": 0,
        "max_active": 1,
        "final_active": 1,
        "final_returned": 0,
        "final_deadended": 0,
        "final_errored": 0,
    }

    with open(step_log_path, "w", encoding="utf-8", buffering=1) as log_fh:
        t_solve0 = time.perf_counter()
    
        def write_log(obj: dict[str, object]) -> None:
            log_fh.write(json.dumps(obj) + "\n")
            log_fh.flush()
    
        def on_timeout() -> None:
            with io_lock:
                elapsed_s = time.perf_counter() - t_solve0
                rss_kb = current_peak_rss_kb()
                write_log({"event": "timeout", "elapsed_s": round(elapsed_s, 6), "peak_rss_kb": rss_kb})
                summary = {
                    "status": "timeout",
                    "pid": pid,
                    "load_s": round(load_s, 6),
                    "loop_total_s": round(elapsed_s, 6),
                    "eval_dt_s": 0.0,
                    "peak_rss_kb": rss_kb,
                    "sol_hex": "",
                    **snapshot,
                }
                summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
                log_fh.close()
            os._exit(124)
    
        with io_lock:
            write_log(
                {
                    "event": "loop_start",
                    "pid": pid,
                    "load_s": round(load_s, 6),
                    "timeout_s": args.timeout,
                }
            )
    
        watchdog = threading.Timer(args.timeout, on_timeout)
        watchdog.daemon = True
        watchdog.start()
    
        timed_out_loop = False
        step_idx = 0
        while simgr.active:
            if (time.perf_counter() - t_solve0) >= args.timeout:
                timed_out_loop = True
                break
    
            t_step0 = time.perf_counter()
            simgr.step()
            dt = time.perf_counter() - t_step0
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
            elapsed_s = time.perf_counter() - t_solve0
    
            with io_lock:
                snapshot["steps_completed"] = step_idx
                snapshot["max_active"] = max(snapshot["max_active"], n_act)
                snapshot["final_active"] = n_act
                snapshot["final_returned"] = n_ret
                snapshot["final_deadended"] = n_dead
                snapshot["final_errored"] = n_err
                write_log(
                    {
                        "event": "step",
                        "step_idx": step_idx,
                        "step_duration_s": round(dt, 6),
                        "elapsed_s": round(elapsed_s, 6),
                        "active": n_act,
                        "returned": n_ret,
                        "deadended": n_dead,
                        "errored": n_err,
                        "active_pcs": [hex(s.addr) for s in simgr.active[:8]],
                    }
                )
    
        loop_total_s = time.perf_counter() - t_solve0
        status = "timeout" if timed_out_loop else "unsat"
        eval_dt_s = 0.0
        sol_hex = ""
    
        if not timed_out_loop:
            returned = simgr.stashes.get("returned", [])
            winners = [st for st in returned if st.solver.satisfiable(extra_constraints=[st.regs.eax == 1])]
            if winners:
                t_eval0 = time.perf_counter()
                sol = winners[0].solver.eval(buf_sym, cast_to=bytes)
                eval_dt_s = time.perf_counter() - t_eval0
                sol_hex = sol.hex()
                status = "solved"
    
        watchdog.cancel()
        rss_kb = current_peak_rss_kb()
        with io_lock:
            write_log(
                {
                    "event": "done",
                    "status": status,
                    "loop_total_s": round(loop_total_s, 6),
                    "eval_dt_s": round(eval_dt_s, 6),
                    "peak_rss_kb": rss_kb,
                }
            )
            log_fh.close()
            summary = {
                "status": status,
                "pid": pid,
                "load_s": round(load_s, 6),
                "loop_total_s": round(loop_total_s, 6),
                "eval_dt_s": round(eval_dt_s, 6),
                "peak_rss_kb": rss_kb,
                "sol_hex": sol_hex,
                **snapshot,
            }
            summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    
        return 0 if status == "solved" else (124 if status == "timeout" else 2)


if __name__ == "__main__":
    sys.exit(main())
