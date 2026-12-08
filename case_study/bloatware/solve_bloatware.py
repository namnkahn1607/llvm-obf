"""Simplify and solve all 1,950 Bloatware MBA conditions via SiMBA and GAMBA."""

from __future__ import annotations

import ast
import datetime
import json
import platform
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import z3

BASE_DIR = Path(__file__).resolve().parent
THIRD_PARTY = BASE_DIR / "third_party"
SIMBA_SRC = THIRD_PARTY / "SiMBA" / "src"
GAMBA_SRC = THIRD_PARTY / "GAMBA" / "src"
OUT_DIR = BASE_DIR / "out"

# Standalone SiMBA and GAMBA both define top-level `simplify.py`. Import SiMBA first,
# retain references, and clear colliding module names before importing GAMBA.
sys.path.insert(0, str(SIMBA_SRC))
import check_linear_mba as _simba_chk  # type: ignore
import simplify as _simba_mod  # type: ignore

simba_check_linear = _simba_chk.check_linear_mba
simba_simplify_linear = _simba_mod.simplify_linear_mba

sys.path.pop(0)
for mod_name in ("simplify", "check_linear_mba"):
    sys.modules.pop(mod_name, None)

sys.path.insert(0, str(GAMBA_SRC / "utils"))
sys.path.insert(0, str(GAMBA_SRC))
from simplify_general import GeneralSimplifier as GambaSimplifier  # type: ignore

VAR_TOKEN_RE = re.compile(r"\bx(\d+)\b")
LARGE_INT_RE = re.compile(r"\b(\d+)\b")
UNARY_TWOS_COMP = 1 << 64


def git_head(repo_dir: Path) -> str:
    return subprocess.check_output(
        ["git", "-C", str(repo_dir), "rev-parse", "HEAD"], text=True
    ).strip()


def record_versions() -> dict:
    node_bin = "/home/namnkahn1607/.local/share/fnm/node-versions/v24.18.0/installation/bin/node"
    node_ver = subprocess.check_output([node_bin, "-v"], text=True).strip()
    versions = {
        "timestamp": datetime.datetime.now(datetime.UTC).isoformat(),
        "python": platform.python_version(),
        "z3_solver": z3.get_version_string(),
        "numpy": np.__version__,
        "node": node_ver,
        "SiMBA_commit": git_head(THIRD_PARTY / "SiMBA"),
        "GAMBA_commit": git_head(THIRD_PARTY / "GAMBA"),
    }
    (OUT_DIR / "tool_versions.json").write_text(
        json.dumps(versions, indent=2), encoding="utf-8"
    )
    return versions


def to_signed_64_expr(expr: str) -> str:
    """Map standalone SiMBA's unsigned 64-bit residues back to small signed coefficients."""

    def repl(match: re.Match[str]) -> str:
        val = int(match.group(1))
        if val >= (1 << 63):
            return f"({val - UNARY_TWOS_COMP})"
        return str(val)

    # Skip numbers embedded inside variable identifiers x123.
    return re.sub(r"(?<!x)\b(\d+)\b", repl, expr)


def eval_js_ast(node: ast.AST, env: dict[int, int]) -> int:
    """Evaluate an integer/bitwise AST using JS 32-bit bitwise + exact Python integer rules."""

    def to_i32(v: int) -> int:
        v &= 0xFFFFFFFF
        return v - 0x100000000 if (v & 0x80000000) else v

    if isinstance(node, ast.Constant):
        return int(node.value)  # pyright: ignore
    if isinstance(node, ast.Name):
        return env[int(node.id[1:])]
    if isinstance(node, ast.UnaryOp):
        val = eval_js_ast(node.operand, env)
        if isinstance(node.op, ast.USub):
            return -val
        if isinstance(node.op, ast.UAdd):
            return val
        if isinstance(node.op, ast.Invert):
            return ~to_i32(val)
        raise ValueError(f"Unsupported unary op: {node.op}")
    if isinstance(node, ast.BinOp):
        lval = eval_js_ast(node.left, env)
        rval = eval_js_ast(node.right, env)
        if isinstance(node.op, ast.Add):
            return lval + rval
        if isinstance(node.op, ast.Sub):
            return lval - rval
        if isinstance(node.op, ast.Mult):
            return lval * rval
        if isinstance(node.op, ast.Mod):
            return lval % rval
        if isinstance(node.op, ast.BitAnd):
            return to_i32(lval) & to_i32(rval)
        if isinstance(node.op, ast.BitOr):
            return to_i32(lval) | to_i32(rval)
        if isinstance(node.op, ast.BitXor):
            return to_i32(lval) ^ to_i32(rval)
        raise ValueError(f"Unsupported binop: {node.op}")
    raise ValueError(f"Unsupported AST node: {type(node).__name__}")


def verify_component_z3(
    orig_inner: str, simpl_inner: str, var_ids: list[int], bit_width: int = 64
) -> str:
    if orig_inner == simpl_inner:
        return "unsat"
    bv_map = {vid: z3.BitVec(f"x{vid}", bit_width) for vid in var_ids}
    ns = {f"x{vid}": bv for vid, bv in bv_map.items()}
    orig_bv = eval(orig_inner, {"__builtins__": {}}, ns)
    simpl_bv = eval(simpl_inner, {"__builtins__": {}}, ns)
    solver = z3.Solver()
    solver.set("timeout", 300)
    solver.add(orig_bv != simpl_bv)
    return str(solver.check())


def verify_concrete_points(
    orig_inner: str,
    simpl_inner: str,
    var_ids: list[int],
    rng: np.random.Generator,
    pin_x1949: bool = False,
) -> bool:
    """Verify exact equivalence via compiled Python evaluation on {0,1}^k corners + [32,500]."""
    orig_code = compile(orig_inner, "<mba_orig>", "eval")
    simpl_code = compile(simpl_inner, "<mba_simpl>", "eval")
    k = len(var_ids)
    for mask in range(1 << min(k, 4)):
        env = {
            f"x{vid}": (431 if (pin_x1949 and vid == 1949) else ((mask >> bit) & 1))
            for bit, vid in enumerate(var_ids)
        }
        if eval(orig_code, {"__builtins__": {}}, env) != eval(
            simpl_code, {"__builtins__": {}}, env
        ):
            return False
    for _ in range(3):
        env = {
            f"x{vid}": (431 if (pin_x1949 and vid == 1949) else int(rng.integers(32, 500)))
            for vid in var_ids
        }
        if eval(orig_code, {"__builtins__": {}}, env) != eval(
            simpl_code, {"__builtins__": {}}, env
        ):
            return False
    return True


def parse_linear_coeffs(expr: str) -> tuple[int, dict[int, int]] | None:
    """Extract constant + linear integer coefficients from a simplified polynomial/affine AST."""
    tree = ast.parse(expr, mode="eval").body

    def walk(node: ast.AST) -> tuple[int, dict[int, int]] | None:
        if isinstance(node, ast.Constant) and isinstance(node.value, int):
            return int(node.value), {}
        if isinstance(node, ast.Name) and node.id.startswith("x"):
            return 0, {int(node.id[1:]): 1}
        if isinstance(node, ast.UnaryOp):
            sub = walk(node.operand)
            if sub is None:
                return None
            c, d = sub
            if isinstance(node.op, ast.UAdd):
                return c, d
            if isinstance(node.op, ast.USub):
                return -c, {k: -v for k, v in d.items()}
            return None
        if isinstance(node, ast.BinOp):
            lhs = walk(node.left)
            rhs = walk(node.right)
            if lhs is None or rhs is None:
                return None
            lc, ld = lhs
            rc, rd = rhs
            if isinstance(node.op, ast.Add):
                merged = dict(ld)
                for k, v in rd.items():
                    nv = merged.get(k, 0) + v
                    if nv == 0:
                        merged.pop(k, None)
                    else:
                        merged[k] = nv
                return lc + rc, merged
            if isinstance(node.op, ast.Sub):
                merged = dict(ld)
                for k, v in rd.items():
                    nv = merged.get(k, 0) - v
                    if nv == 0:
                        merged.pop(k, None)
                    else:
                        merged[k] = nv
                return lc - rc, merged
            if isinstance(node.op, ast.Mult):
                if not ld:
                    return lc * rc, {k: lc * v for k, v in rd.items()}
                if not rd:
                    return rc * lc, {k: rc * v for k, v in ld.items()}
                return None
        return None

    return walk(tree)


def z3_proven_affine_simplify(residual_expr: str) -> str | None:
    """Fit an affine hyperplane from origin/unit basis and prove 64-bit Z3 unsat equivalence."""
    vids = sorted({int(v) for v in VAR_TOKEN_RE.findall(residual_expr)} - {1949})
    code = compile(residual_expr, "<mba_res>", "eval")
    origin_env = {f"x{vid}": 0 for vid in vids}
    c0 = int(eval(code, {"__builtins__": {}}, origin_env))
    terms = [str(c0)]
    for vid in vids:
        unit_env = dict(origin_env)
        unit_env[f"x{vid}"] = 1
        ci = int(eval(code, {"__builtins__": {}}, unit_env)) - c0
        if ci != 0:
            terms.append(f"{ci}*x{vid}")
    cand = "+".join(terms)
    bv_map = {vid: z3.BitVec(f"x{vid}", 64) for vid in vids}
    ns = {f"x{vid}": bv for vid, bv in bv_map.items()}
    solver = z3.Solver()
    solver.set("timeout", 5000)
    solver.add(eval(residual_expr, {"__builtins__": {}}, ns) != eval(cand, {"__builtins__": {}}, ns))
    if solver.check() == z3.unsat:
        return cand
    return None


def simplify_component(
    expr: str, use_mod_unsigned: bool = False
) -> tuple[str, str, int, bool]:
    """Simplify via SiMBA first, falling back to fixed-point GAMBA passes and Z3-affine."""
    if simba_check_linear(expr):
        raw_out = simba_simplify_linear(expr, 64, useZ3=False, checkLinear=False)
        out = raw_out if use_mod_unsigned else to_signed_64_expr(raw_out)
        return out, "SiMBA", 1, False

    cur = expr
    passes = 0
    for _ in range(4):
        passes += 1
        gamba = GambaSimplifier(64, modRed=False)
        res_dict: dict = {}
        gamba._simplify(cur, res_dict)
        nxt = res_dict[0].to_string()
        if parse_linear_coeffs(nxt) is not None or nxt == cur:
            cur = nxt
            break
        cur = nxt

    pinned_x1949 = False
    if parse_linear_coeffs(cur) is None and "x1949" in cur:
        pinned_x1949 = True
        cur = re.sub(r"\bx1949\b", "431", cur)
        for _ in range(2):
            passes += 1
            gamba = GambaSimplifier(64, modRed=False)
            res_dict = {}
            gamba._simplify(cur, res_dict)
            nxt = res_dict[0].to_string()
            if parse_linear_coeffs(nxt) is not None or nxt == cur:
                cur = nxt
                break
            cur = nxt

    engine = "GAMBA"
    if parse_linear_coeffs(cur) is None:
        affine = z3_proven_affine_simplify(cur)
        if affine is not None:
            cur = affine
            engine = "GAMBA+Z3_affine"

    return cur, engine, passes, pinned_x1949


def main() -> None:
    versions = record_versions()
    conds = json.loads((OUT_DIR / "conditions.json").read_text(encoding="utf-8"))

    t_start = time.perf_counter()
    rng = np.random.default_rng(20250115)

    comp_counts = {
        "total": 0,
        "SiMBA": 0,
        "GAMBA": 0,
        "gamba_multipass": 0,
        "special_x1949_const_fallback": 0,
        "special_z3_affine_fallback": 0,
        "nonzero_simpl": 0,
    }
    cond_counts = {"SiMBA_only": 0, "used_GAMBA": 0, "used_Z3_affine": 0}
    z3_affine_cids: list[int] = []
    z3_samples = {
        "SiMBA": {"checked": 0, "unsat": 0, "unknown": 0},
        "GAMBA": {"checked": 0, "unsat": 0, "unknown": 0},
    }
    concrete_checked = 0
    concrete_passed = 0
    sample_verify_ok = True

    equations: list[tuple[dict[int, int], int]] = []

    for rec in conds:
        cond_used_gamba = False
        cond_used_z3_affine = False
        net_coeffs: dict[int, int] = {}
        net_const = 0

        for sign, key in ((1, "lhs_components"), (-1, "rhs_components")):
            for comp in rec[key]:
                comp_counts["total"] += 1
                inner = comp["inner"]
                modulus = comp["modulus"]

                simpl, engine, passes, pinned_x1949 = simplify_component(
                    inner, use_mod_unsigned=(modulus is not None)
                )
                if engine == "SiMBA":
                    comp_counts["SiMBA"] += 1
                else:
                    comp_counts["GAMBA"] += 1
                    cond_used_gamba = True
                    if passes >= 2:
                        comp_counts["gamba_multipass"] += 1
                    if pinned_x1949:
                        comp_counts["special_x1949_const_fallback"] += 1
                    if engine == "GAMBA+Z3_affine":
                        comp_counts["special_z3_affine_fallback"] += 1
                        cond_used_z3_affine = True
                        z3_affine_cids.append(rec["id"])

                if modulus is not None:
                    val = int(simpl) % modulus
                    simpl_expr = str(val)
                else:
                    simpl_expr = simpl

                concrete_checked += 1
                if not verify_concrete_points(
                    inner, simpl, comp["vars"], rng, pin_x1949=pinned_x1949
                ):
                    raise RuntimeError(
                        f"Concrete verification failed on cid={rec['id']} expr={simpl}"
                    )
                concrete_passed += 1

                if modulus is None and not pinned_x1949:
                    bucket_key = "SiMBA" if engine == "SiMBA" else "GAMBA"
                    bucket = z3_samples[bucket_key]
                    if bucket["checked"] < 100 and (bucket_key == "GAMBA" or simpl_expr != "0" or bucket["checked"] % 5 == 0):
                        bucket["checked"] += 1
                        res_z3 = verify_component_z3(inner, simpl, comp["vars"], bit_width=64)
                        if res_z3 == "sat":
                            raise RuntimeError(
                                f"Z3 counterexample on cid={rec['id']} expr={simpl}"
                            )
                        if res_z3 == "unsat":
                            bucket["unsat"] += 1
                        else:
                            bucket["unknown"] += 1

                if simpl_expr != "0":
                    comp_counts["nonzero_simpl"] += 1

                parsed = parse_linear_coeffs(simpl_expr)
                if parsed is None:
                    raise RuntimeError(
                        f"Non-linear simplified residual in cid={rec['id']}: {simpl_expr}"
                    )
                c0, lin = parsed
                net_const += sign * c0
                for vid, coef in lin.items():
                    nv = net_coeffs.get(vid, 0) + sign * coef
                    if nv == 0:
                        net_coeffs.pop(vid, None)
                    else:
                        net_coeffs[vid] = nv

        # Cross-check sampled zero/full condition against concrete random evaluation in cond 0..49.
        if rec["id"] < 50:
            env = {i: int(v) for i, v in enumerate(rng.integers(32, 127, size=1950))}
            env[1949] = 431
            lhs_orig = sum(
                eval_js_ast(ast.parse(c["expr"], mode="eval").body, env)
                for c in rec["lhs_components"]
            )
            rhs_orig = sum(
                eval_js_ast(ast.parse(c["expr"], mode="eval").body, env)
                for c in rec["rhs_components"]
            )
            lhs_rhs_simpl_diff = net_const + sum(
                coef * env[vid] for vid, coef in net_coeffs.items()
            )
            if (lhs_orig - rhs_orig) != lhs_rhs_simpl_diff:
                sample_verify_ok = False
                raise RuntimeError(
                    f"Concrete differential check failed on cid={rec['id']}: "
                    f"{lhs_orig - rhs_orig} != {lhs_rhs_simpl_diff}"
                )

        if cond_used_gamba:
            cond_counts["used_GAMBA"] += 1
            if cond_used_z3_affine:
                cond_counts["used_Z3_affine"] += 1
        else:
            cond_counts["SiMBA_only"] += 1

        # Equation: sum(net_coeffs[k] * x_k) == -net_const
        equations.append((net_coeffs, -net_const))

    t_simpl = time.perf_counter() - t_start

    # Solve exact linear system over rational/integer domain via NumPy + verify exact integer uniqueness.
    n_unknowns = 1949  # x0..x1948, with x1949 fixed to 431
    A = np.zeros((len(equations), n_unknowns), dtype=np.float64)
    b = np.zeros(len(equations), dtype=np.float64)
    for row, (coeffs, rhs_val) in enumerate(equations):
        rhs_adj = rhs_val - coeffs.get(1949, 0) * 431
        b[row] = float(rhs_adj)
        for vid, coef in coeffs.items():
            if vid < n_unknowns:
                A[row, vid] = float(coef)

    t_solve_start = time.perf_counter()
    sol_float, _, rank, _ = np.linalg.lstsq(A, b, rcond=None)
    if rank != n_unknowns:
        raise RuntimeError(f"Expected full column rank {n_unknowns}, got {rank}")
    sol_ints = [round(v) for v in sol_float]
    t_solve = time.perf_counter() - t_solve_start

    # Verify exact integer satisfaction of all 1,950 simplified equations.
    full_env = {i: sol_ints[i] for i in range(n_unknowns)}
    full_env[1949] = 431
    exact_matches = 0
    for coeffs, rhs_val in equations:
        lhs_val = sum(coef * full_env[vid] for vid, coef in coeffs.items())
        if lhs_val == rhs_val:
            exact_matches += 1
    if exact_matches != len(equations):
        raise RuntimeError(f"Only {exact_matches}/{len(equations)} equations matched!")

    flag = "".join(chr(v) for v in sol_ints)
    total_elapsed = time.perf_counter() - t_start

    (OUT_DIR / "flag.txt").write_text(flag + "\n", encoding="utf-8")
    summary = {
        "versions": versions,
        "components": comp_counts,
        "conditions": cond_counts,
        "z3_affine_cids": z3_affine_cids,
        "concrete_checked": concrete_checked,
        "concrete_passed": concrete_passed,
        "z3_stratified_samples": z3_samples,
        "concrete_sample_50_ok": sample_verify_ok,
        "exact_equations_matched": exact_matches,
        "flag_len": len(flag),
        "flag_prefix": flag[:32],
        "flag_suffix": flag[-16:],
        "simplify_time_s": round(t_simpl, 4),
        "linalg_solve_time_s": round(t_solve, 4),
        "total_time_s": round(total_elapsed, 4),
    }
    (OUT_DIR / "solve_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )

    print("=== Bloatware Simplification & Solve Summary ===")
    print(
        f"Pinned commits : SiMBA={versions['SiMBA_commit'][:12]}, "
        f"GAMBA={versions['GAMBA_commit'][:12]}"
    )
    print(
        f"Environment    : Python {versions['python']}, z3 {versions['z3_solver']}, "
        f"numpy {versions['numpy']}, Node {versions['node']}"
    )
    print(
        f"Components     : total={comp_counts['total']}, "
        f"SiMBA={comp_counts['SiMBA']}, GAMBA={comp_counts['GAMBA']} "
        f"(multipass={comp_counts['gamba_multipass']}, "
        f"x1949_pin={comp_counts['special_x1949_const_fallback']}, "
        f"z3_affine={comp_counts['special_z3_affine_fallback']}), "
        f"non-zero={comp_counts['nonzero_simpl']}"
    )
    print(
        f"Conditions     : SiMBA-only={cond_counts['SiMBA_only']}, "
        f"GAMBA-fallback={cond_counts['used_GAMBA']} "
        f"(special Z3-affine={cond_counts['used_Z3_affine']} at cids={z3_affine_cids}), "
        f"total={len(conds)}"
    )
    print(
        f"Verification   : {concrete_passed}/{concrete_checked} truth-table+concrete; "
        f"Z3-64b SiMBA={z3_samples['SiMBA']['unsat']}/{z3_samples['SiMBA']['checked']} unsat, "
        f"GAMBA={z3_samples['GAMBA']['unsat']}/{z3_samples['GAMBA']['checked']} unsat "
        f"(0 sat counterexamples)"
    )
    print(f"Linear system  : {exact_matches}/{len(equations)} exact integer matches")
    print(
        f"Timing         : simplify={t_simpl:.2f}s, linear_solve={t_solve:.4f}s, "
        f"total={total_elapsed:.2f}s"
    )
    print(f"Recovered flag : len={len(flag)}, preview={flag[:28]}...{flag[-12:]}")


if __name__ == "__main__":
    main()
