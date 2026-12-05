#!/usr/bin/env python3
"""Aggregate Claim A, native runtime, and angr results into summary_table.csv and 4 figures."""

from __future__ import annotations

import csv
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import z3

CHALLENGES = [
    "a1_arx32",
    "a2_arx64",
    "b1_staged32",
    "b2_staged64",
    "c1_feistel64",
    "d1_ctrl32",
    "e1_sum32",
]

SHORT_LABELS = {
    "a1_arx32": "A1\n(ARX32)",
    "a2_arx64": "A2\n(ARX64)",
    "b1_staged32": "B1\n(Stg32)",
    "b2_staged64": "B2\n(Stg64)",
    "c1_feistel64": "C1\n(Feist64)",
    "d1_ctrl32": "D1\n[Ctrl]",
    "e1_sum32": "E1\n[NonBij]",
}

SHORT_TAG = {
    "a1_arx32": "A1",
    "a2_arx64": "A2",
    "b1_staged32": "B1",
    "b2_staged64": "B2",
    "c1_feistel64": "C1",
    "d1_ctrl32": "D1",
    "e1_sum32": "E1",
}

MODES = ["none", "mba-linear", "mba-opaque", "mba-poly", "mba-combined"]

MODE_COLORS = {
    "none": "#4C566A",
    "mba-linear": "#0072B2",
    "mba-opaque": "#E69F00",
    "mba-poly": "#009E73",
    "mba-combined": "#D55E00",
}

MODE_MARKERS = {
    "none": "o",
    "mba-linear": "s",
    "mba-opaque": "^",
    "mba-poly": "D",
    "mba-combined": "P",
}


def load_step_trace(path: Path) -> tuple[list[int], list[float]]:
    steps: list[int] = []
    dts: list[float] = []
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            ev = json.loads(line)
            if ev.get("event") == "step":
                steps.append(int(ev["step_idx"]))
                dts.append(float(ev["step_duration_s"]))
    return steps, dts


def build_summary_table(results_dir: Path) -> list[dict[str, object]]:
    with open(results_dir / "claim_a_metrics.csv", encoding="utf-8", newline="") as f:
        claim_rows = {
            (r["challenge"], r["mode"]): r
            for r in csv.DictReader(f)
            if r["scope"] == "check"
        }
    with open(results_dir / "runtime_overhead.csv", encoding="utf-8", newline="") as f:
        rt_rows = {
            (r["challenge"], r["mode"]): r
            for r in csv.DictReader(f)
        }
    angr_by_cell: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    with open(results_dir / "angr_runs.csv", encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            angr_by_cell[(r["challenge"], r["mode"])].append(r)

    none_means: dict[str, float] = {}
    none_rss_means: dict[str, float] = {}
    for ch in CHALLENGES:
        rs = angr_by_cell[(ch, "none")]
        none_means[ch] = statistics.mean(float(r["loop_total_s"]) for r in rs)
        none_rss_means[ch] = statistics.mean(int(r["peak_rss_kb"]) for r in rs) / 1024.0

    summary: list[dict[str, object]] = []
    for ch in CHALLENGES:
        for mode in MODES:
            cl = claim_rows[(ch, mode)]
            rt = rt_rows[(ch, mode)]
            rs = sorted(angr_by_cell[(ch, mode)], key=lambda x: int(x["rep"]))
            r1, r2 = rs[0], rs[1]
            solved_cnt = sum(1 for x in rs if x["status"] == "solved")
            censored = solved_cnt < len(rs)

            l1 = float(r1["loop_total_s"])
            l2 = float(r2["loop_total_s"])
            rss_mib = statistics.mean(int(x["peak_rss_kb"]) for x in rs) / 1024.0
            rss_ratio = rss_mib / none_rss_means[ch]

            if not censored:
                loop_mean = (l1 + l2) / 2.0
                slowdown = loop_mean / none_means[ch]
                loop_mean_str = f"{loop_mean:.4f}"
                loop_display = f"{loop_mean:.3f}s"
                slowdown_str = f"{slowdown:.3f}"
                slowdown_lb_str = f"{slowdown:.3f}"
                eval_mean_str = f"{(float(r1['eval_dt_s']) + float(r2['eval_dt_s'])) / 2.0:.4f}"
            else:
                timeout_s = float(r1["timeout_s"])
                lb = timeout_s / none_means[ch]
                loop_mean_str = ""
                loop_display = f">={timeout_s:.0f}s"
                slowdown_str = ""
                slowdown_lb_str = f"{lb:.3f}"
                eval_mean_str = ""

            summary.append(
                {
                    "challenge": ch,
                    "mode": mode,
                    "ir_insns": int(cl["ir_insns"]),
                    "ir_insns_ratio": cl["ir_insns_ratio"],
                    "bb_delta": int(cl["bb_delta"]),
                    "cfg_edges_delta": int(cl["cfg_edges_delta"]),
                    "add32_64": int(cl["add32_64"]),
                    "asm_insns": int(cl["asm_insns"]),
                    "check_bytes": int(cl["check_bytes"]),
                    "check_bytes_ratio": cl["check_bytes_ratio"],
                    "obj_text_bytes": int(cl["obj_text_bytes"]),
                    "native_median_ns": rt["median_ns"],
                    "native_overhead_ratio": rt["overhead_ratio"],
                    "solved_count": solved_cnt,
                    "censored": censored,
                    "loop_rep1_s": f"{l1:.4f}",
                    "loop_rep2_s": f"{l2:.4f}",
                    "loop_mean_s": loop_mean_str,
                    "loop_display": loop_display,
                    "slowdown_vs_none": slowdown_str,
                    "slowdown_lower_bound": slowdown_lb_str,
                    "max_step_mean_s": f"{(float(r1['max_step_s']) + float(r2['max_step_s'])) / 2.0:.4f}",
                    "eval_mean_s": eval_mean_str,
                    "steps_completed": f"{r1['steps_completed']}/{r2['steps_completed']}",
                    "max_active": max(int(r1["max_active"]), int(r2["max_active"])),
                    "final_returned": f"{r1['final_returned']}/{r2['final_returned']}",
                    "peak_rss_mib_mean": f"{rss_mib:.1f}",
                    "rss_ratio": f"{rss_ratio:.3f}",
                }
            )

    out_csv = results_dir / "summary_table.csv"
    fields = list(summary[0].keys())
    with open(out_csv, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(summary)
    print(f"[INFO] Wrote {out_csv} ({len(summary)} rows)")
    return summary


def plot_fig1_solve_time(summary: list[dict[str, object]], fig_dir: Path) -> None:
    by_cell = {(r["challenge"], r["mode"]): r for r in summary}
    x = np.arange(len(CHALLENGES))
    width = 0.155
    offsets = np.linspace(-2 * width, 2 * width, len(MODES))

    fig, ax = plt.subplots(figsize=(12.5, 5.4), dpi=300)
    for m_idx, mode in enumerate(MODES):
        heights = []
        yerr_low = []
        yerr_high = []
        censored_flags = []
        for ch in CHALLENGES:
            r = by_cell[(ch, mode)]
            if r["censored"]:
                heights.append(180.0)
                yerr_low.append(0.0)
                yerr_high.append(0.0)
                censored_flags.append(True)
            else:
                l1 = float(r["loop_rep1_s"])  # pyright: ignore
                l2 = float(r["loop_rep2_s"])  # pyright: ignore
                mean = float(r["loop_mean_s"])  # pyright: ignore
                heights.append(mean)
                yerr_low.append(max(0.0, mean - min(l1, l2)))
                yerr_high.append(max(0.0, max(l1, l2) - mean))
                censored_flags.append(False)

        xpos = x + offsets[m_idx]
        bars = ax.bar(
            xpos,
            heights,
            width=width * 0.92,
            color=MODE_COLORS[mode],
            edgecolor="#2E3440",
            linewidth=0.6,
            label=mode,
            zorder=3,
        )
        for i, (bar, is_to) in enumerate(zip(bars, censored_flags)):
            if is_to:
                bar.set_hatch("///")
                ax.text(
                    bar.get_x() + bar.get_width() / 2.0,
                    198.0,
                    "TO",
                    ha="center",
                    va="bottom",
                    fontsize=7.5,
                    fontweight="bold",
                    color="#B00020",
                )
            else:
                ax.errorbar(
                    xpos[i],
                    heights[i],
                    yerr=[[yerr_low[i]], [yerr_high[i]]],
                    fmt="none",
                    ecolor="#111111",
                    elinewidth=1.0,
                    capsize=2.5,
                    zorder=4,
                )

    ax.axhline(180.0, color="#B00020", linestyle="--", linewidth=1.2, zorder=2, label="Timeout T = 180s")
    ax.axvline(4.5, color="#888888", linestyle=":", linewidth=1.1, zorder=1)
    ax.set_yscale("log")
    ax.set_ylim(0.04, 650.0)
    ax.set_xticks(x)
    ax.set_xticklabels([SHORT_LABELS[c] for c in CHALLENGES], fontsize=9.5)
    ax.set_ylabel("angr step-loop duration (seconds, log scale)", fontsize=10.5)
    ax.set_title("angr Solve Time Across 7 Challenges × 5 Obfuscation Modes (T = 180s, reps = 2)", fontsize=12, pad=28)
    ax.grid(axis="y", which="major", linestyle="-", alpha=0.25, zorder=0)
    ax.legend(ncol=6, fontsize=8.5, loc="lower center", bbox_to_anchor=(0.5, 1.005), frameon=True)
    ax.text(2.0, 420.0, "Main bijective corpus (A1–C1)", ha="center", fontsize=8.8, color="#444444")
    ax.text(5.5, 420.0, "Control & Probe", ha="center", fontsize=8.8, color="#444444")

    fig.tight_layout()
    out = fig_dir / "fig1_angr_solve_time.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    print(f"[INFO] Saved {out}")


def plot_fig2_timeout_and_rss(summary: list[dict[str, object]], fig_dir: Path) -> None:
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.2, 5.0), dpi=300, gridspec_kw={"width_ratios": [1.0, 1.8]})

    # Left: Timeout rate by mode
    to_rates = []
    to_counts = []
    for mode in MODES:
        rows = [r for r in summary if r["mode"] == mode]
        timed_out_runs = sum(2 - int(r["solved_count"]) for r in rows)  # pyright: ignore
        to_counts.append(timed_out_runs)
        to_rates.append(100.0 * timed_out_runs / (2 * len(rows)))

    xm = np.arange(len(MODES))
    bars = ax1.bar(
        xm,
        to_rates,
        width=0.58,
        color=[MODE_COLORS[m] for m in MODES],
        edgecolor="#2E3440",
        linewidth=0.7,
        zorder=3,
    )
    for bar, cnt, rate in zip(bars, to_counts, to_rates):
        ax1.text(
            bar.get_x() + bar.get_width() / 2.0,
            rate + 2.0,
            f"{cnt}/14\n({rate:.0f}%)",
            ha="center",
            va="bottom",
            fontsize=8.5,
            fontweight="bold",
        )
    ax1.set_ylim(0, 75)
    ax1.set_xticks(xm)
    ax1.set_xticklabels(MODES, rotation=20, ha="right", fontsize=9)
    ax1.set_ylabel("Solver Timeout Rate (% at T = 180s)", fontsize=10)
    ax1.set_title("Mode-Level Timeout Rate (14 runs/mode)", fontsize=11)
    ax1.grid(axis="y", alpha=0.25, zorder=0)

    # Right: Peak RSS per challenge x mode
    by_cell = {(r["challenge"], r["mode"]): r for r in summary}
    xc = np.arange(len(CHALLENGES))
    width = 0.155
    offsets = np.linspace(-2 * width, 2 * width, len(MODES))
    for m_idx, mode in enumerate(MODES):
        rss_vals = [float(by_cell[(ch, mode)]["peak_rss_mib_mean"]) for ch in CHALLENGES]  # pyright: ignore
        bars2 = ax2.bar(
            xc + offsets[m_idx],
            rss_vals,
            width=width * 0.92,
            color=MODE_COLORS[mode],
            edgecolor="#2E3440",
            linewidth=0.5,
            label=mode,
            zorder=3,
        )
        if mode == "mba-combined":
            for ch_idx, bar in enumerate(bars2):
                if rss_vals[ch_idx] > 700:
                    ax2.text(
                        bar.get_x() + bar.get_width() / 2.0,
                        rss_vals[ch_idx] + 20,
                        f"{rss_vals[ch_idx]:.0f}",
                        ha="center",
                        va="bottom",
                        fontsize=7.5,
                        fontweight="bold",
                        color="#8C2D04",
                    )

    ax2.set_ylim(0, 1290)
    ax2.set_xticks(xc)
    ax2.set_xticklabels([SHORT_LABELS[c] for c in CHALLENGES], fontsize=8.8)
    ax2.set_ylabel("Mean Subprocess Peak RSS (MiB)", fontsize=10)
    ax2.set_title("Isolated Worker Peak Memory Footprint", fontsize=11)
    ax2.grid(axis="y", alpha=0.25, zorder=0)
    ax2.legend(fontsize=8.2, loc="upper left", ncol=2, frameon=True)

    fig.tight_layout()
    out = fig_dir / "fig2_timeout_and_rss.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    print(f"[INFO] Saved {out}")


def plot_fig3_pareto(summary: list[dict[str, object]], fig_dir: Path) -> None:
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.2, 5.4), dpi=300, sharey=True)

    offsets_by_key = {
        "check_bytes_ratio": {
            ("a1_arx32", "mba-opaque"): (6, -12),
            ("a1_arx32", "mba-combined"): (6, 4),
            ("a2_arx64", "mba-opaque"): (6, -4),
            ("a2_arx64", "mba-combined"): (-24, 6),
            ("b1_staged32", "mba-opaque"): (6, 4),
            ("b1_staged32", "mba-combined"): (-32, 6),
            ("b2_staged64", "mba-opaque"): (-24, -4),
            ("b2_staged64", "mba-combined"): (6, 6),
            ("c1_feistel64", "mba-combined"): (6, -6),
            ("d1_ctrl32", "mba-combined"): (6, 4),
            ("e1_sum32", "mba-opaque"): (-30, -10),
            ("e1_sum32", "mba-combined"): (-26, 7),
        },
        "native_overhead_ratio": {
            ("a1_arx32", "mba-opaque"): (6, 4),
            ("a1_arx32", "mba-combined"): (6, 5),
            ("a2_arx64", "mba-opaque"): (6, -4),
            ("a2_arx64", "mba-combined"): (6, 3),
            ("b1_staged32", "mba-opaque"): (6, -9),
            ("b1_staged32", "mba-combined"): (-24, 8),
            ("b2_staged64", "mba-opaque"): (6, 5),
            ("b2_staged64", "mba-combined"): (6, 5),
            ("c1_feistel64", "mba-combined"): (6, -6),
            ("d1_ctrl32", "mba-combined"): (6, 4),
            ("e1_sum32", "mba-opaque"): (-24, -12),
            ("e1_sum32", "mba-combined"): (-24, 7),
        },
    }

    for ax, x_key, xlabel, title in [
        (ax1, "check_bytes_ratio", "check() Machine-Code Size Overhead (× none)", "Code-Size Budget vs. angr Slowdown"),
        (ax2, "native_overhead_ratio", "Native Runtime Overhead (× none)", "Runtime Overhead vs. angr Slowdown"),
    ]:
        label_offsets = offsets_by_key[x_key]
        ax.axhline(1.0, color="#666666", linestyle="--", linewidth=1.0, zorder=1)
        for r in summary:
            mode = str(r["mode"])
            if mode == "none":
                continue
            ch = str(r["challenge"])
            xv = float(r[x_key])  # pyright: ignore
            yv = float(r["slowdown_lower_bound"])  # pyright: ignore
            censored = bool(r["censored"])
            marker = "^" if censored else "o"
            edge = "#B00020" if censored else "#1E1E1E"
            size = 75 if censored else 55

            ax.scatter(
                xv,
                yv,
                s=size,
                c=MODE_COLORS[mode],
                marker=marker,
                edgecolors=edge,
                linewidths=1.0,
                alpha=0.92,
                zorder=4,
            )
            if (ch, mode) in label_offsets:
                dx, dy = label_offsets[(ch, mode)]
                txt = f"{SHORT_TAG[ch]}" + (" (≥)" if censored else "")
                ax.annotate(
                    txt,
                    (xv, yv),
                    xytext=(dx, dy),
                    textcoords="offset points",
                    fontsize=7.5,
                    color="#222222",
                    zorder=5,
                )

        ax.set_yscale("log")
        ax.set_ylim(0.03, 900.0)
        ax.set_xlabel(xlabel, fontsize=10)
        ax.set_title(title, fontsize=11)
        ax.grid(True, which="major", alpha=0.25, zorder=0)

    ax1.set_ylabel("angr Slowdown Factor vs. none (log scale)", fontsize=10)
    ax1.set_xlim(0.8, 9.8)
    ax2.set_xlim(0.8, 17.5)

    # Shared clean legend
    handles = [
        plt.Line2D([0], [0], marker="o", color="w", markerfacecolor=MODE_COLORS[m], markeredgecolor="#1E1E1E", markersize=8, label=m)  # pyright: ignore
        for m in MODES
        if m != "none"
    ] + [
        plt.Line2D([0], [0], marker="o", color="w", markerfacecolor="#888888", markeredgecolor="#1E1E1E", markersize=7, label="2/2 solved"),  # pyright: ignore
        plt.Line2D([0], [0], marker="^", color="w", markerfacecolor="#888888", markeredgecolor="#B00020", markersize=8,   label="Timeout lower bound (>=)"),  # pyright: ignore
    ]
    fig.legend(handles=handles, loc="upper center", ncol=6, fontsize=8.5, frameon=True, bbox_to_anchor=(0.5, 0.99))
    fig.tight_layout(rect=[0, 0, 1, 0.91])  # pyright: ignore
    out = fig_dir / "fig3_overhead_pareto.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    print(f"[INFO] Saved {out}")


def plot_fig4_step_profile(results_dir: Path, fig_dir: Path) -> None:
    steps_dir = results_dir / "steps"
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.2, 5.0), dpi=300)

    for mode in MODES:
        s_a2, dt_a2 = load_step_trace(steps_dir / f"a2_arx64.{mode}.rep1.jsonl")
        lbl = f"{mode} (stalled >step 4)" if mode == "mba-opaque" else mode
        ax1.plot(
            s_a2,
            dt_a2,
            marker=MODE_MARKERS[mode],
            color=MODE_COLORS[mode],
            linewidth=1.8,
            markersize=6,
            label=lbl,
        )
    ax1.set_yscale("log")
    ax1.set_xticks([1, 2, 3, 4, 5, 6])
    ax1.set_ylim(0.001, 120)
    ax1.set_xlabel("simgr.step() index", fontsize=10)
    ax1.set_ylabel("step_duration (s, log scale)", fontsize=10)
    ax1.set_title("A2 (a2_arx64, rep 1): Fork Spike at Step 5", fontsize=11)
    ax1.grid(True, which="major", alpha=0.25)
    ax1.legend(fontsize=8.2, loc="upper left", frameon=True)

    for mode in MODES:
        s_b1, dt_b1 = load_step_trace(steps_dir / f"b1_staged32.{mode}.rep1.jsonl")
        lbl = f"{mode} (stalled @65)" if mode == "mba-combined" else mode
        ax2.plot(
            s_b1,
            dt_b1,
            color=MODE_COLORS[mode],
            linewidth=1.3 if mode != "none" else 1.5,
            alpha=0.9,
            label=lbl,
        )
    for fork_step in (65, 130, 195):
        ax2.axvline(fork_step, color="#888888", linestyle=":", linewidth=1.0)
        ax2.text(fork_step - 3, 55, f"S{fork_step}", ha="right", fontsize=7.5, color="#444444")

    ax2.set_yscale("log")
    ax2.set_ylim(0.0008, 90)
    ax2.set_xlabel("simgr.step() index (196 steps total)", fontsize=10)
    ax2.set_ylabel("step_duration (s, log scale)", fontsize=10)
    ax2.set_title("B1 (b1_staged32, rep 1): Latency Isolated to 3 Stage Forks", fontsize=11)
    ax2.grid(True, which="major", alpha=0.25)
    ax2.legend(fontsize=8.2, loc="lower right", frameon=True)

    fig.tight_layout()
    out = fig_dir / "fig4_step_latency_profile.png"
    fig.savefig(out, dpi=300)
    plt.close(fig)
    print(f"[INFO] Saved {out}")


def verify_z3_som_mechanism() -> None:
    print("\n=== Z3 Sum-of-Monomials (som=True) Mechanistic Check ===")
    a2, a1, a0 = 0x2B5A0000, 0xD101B55B, 0x5EED1234
    b2, b1, b0 = 0xF1220000, 0x33BF72D3, 0xA892D724
    x, a, b = z3.BitVecs("x a b", 32)
    f = lambda v: ((a2 * v) + a1) * v + a0
    finv = lambda v: ((b2 * v) + b1) * v + b0
    lin = (a ^ b) + ((a & b) << 1)
    Z = (a & ~b) + (~a & b) + (a & b) + ~(a | b) + 1

    tactic = z3.With("simplify", som=True, flat=True)
    for name, expr in [
        ("mba-poly core finv(f(x))", finv(f(x))),
        ("mba-poly full finv(f(lin))", finv(f(lin))),
        ("mba-opaque (a+b)+Z", (a + b) + Z),
        ("mba-combined finv(f(lin)+Z)", finv(f(lin) + Z)),
    ]:
        g = z3.Goal()
        g.add(expr == 0x12345678)
        res = str(tactic(g)).replace("\n", " ")
        print(f"  {name:<28} -> len={len(res):4d} | {res[:115]}")


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    results_dir = repo_root / "results"
    fig_dir = results_dir / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    summary = build_summary_table(results_dir)
    plot_fig1_solve_time(summary, fig_dir)
    plot_fig2_timeout_and_rss(summary, fig_dir)
    plot_fig3_pareto(summary, fig_dir)
    plot_fig4_step_profile(results_dir, fig_dir)
    verify_z3_som_mechanism()
    return 0


if __name__ == "__main__":
    sys.exit(main())
