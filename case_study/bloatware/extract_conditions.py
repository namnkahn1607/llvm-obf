"""Original extractor and connected-component decomposer for Bloatware chal.js."""

from __future__ import annotations

import json
import re
import statistics
from pathlib import Path

VAR_RE = re.compile(r"_0x2a129d\[(0x[0-9a-fA-F]+)\]")
HEX_RE = re.compile(r"\b0x([0-9a-fA-F]+)\b")
MOD_SUFFIX_RE = re.compile(r"^\((.+)\)%(1024|2048)$")


def split_top_level_plus(expr: str) -> list[str]:
    terms: list[str] = []
    depth = 0
    start = 0
    for idx, ch in enumerate(expr):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "+" and depth == 0:
            terms.append(expr[start:idx])
            start = idx + 1
    terms.append(expr[start:])
    return terms


def normalize_tokens(expr: str) -> tuple[str, list[int]]:
    """Rewrite array indexing to x<dec>, constants to decimal, and exponent 2**k."""
    vars_found: set[int] = set()

    def repl_var(m: re.Match[str]) -> str:
        idx = int(m.group(1), 16)
        vars_found.add(idx)
        return f"x{idx}"

    out = VAR_RE.sub(repl_var, expr)
    out = out.replace("0x2**0xa", "1024").replace("0x2**0xb", "2048")
    out = HEX_RE.sub(lambda m: str(int(m.group(1), 16)), out)
    return out, sorted(vars_found)


def group_connected_components(side_expr: str) -> list[dict]:
    """Partition top-level additive terms, isolating modulo terms from Union-Find merging."""
    norm_side, _ = normalize_tokens(side_expr)
    terms = split_top_level_plus(norm_side)

    mod_components: list[dict] = []
    plain_terms: list[str] = []
    for term in terms:
        mod_match = MOD_SUFFIX_RE.match(term)
        if mod_match:
            inner = mod_match.group(1)
            modulus = int(mod_match.group(2))
            vars_in_mod = sorted(set(int(v) for v in re.findall(r"\bx(\d+)\b", inner)))
            mod_components.append(
                {
                    "expr": term,
                    "inner": inner,
                    "modulus": modulus,
                    "vars": vars_in_mod,
                }
            )
        else:
            plain_terms.append(term)

    term_vars = [set(int(v) for v in re.findall(r"\bx(\d+)\b", t)) for t in plain_terms]
    parent = list(range(len(plain_terms)))

    def find(node: int) -> int:
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    owner: dict[int, int] = {}
    for idx, vset in enumerate(term_vars):
        for var_id in vset:
            if var_id in owner:
                parent[find(idx)] = find(owner[var_id])
            else:
                owner[var_id] = idx

    grouped: dict[int, list[str]] = {}
    grouped_vars: dict[int, set[int]] = {}
    for idx, term in enumerate(plain_terms):
        root = find(idx)
        grouped.setdefault(root, []).append(term)
        grouped_vars.setdefault(root, set()).update(term_vars[idx])

    components: list[dict] = []
    for root in sorted(grouped):
        expr = "+".join(grouped[root])
        components.append(
            {
                "expr": expr,
                "inner": expr,
                "modulus": None,
                "vars": sorted(grouped_vars[root]),
            }
        )
    components.extend(mod_components)
    return components


def main() -> None:
    base_dir = Path(__file__).resolve().parent
    chal_path = base_dir / "chal.js"
    out_dir = base_dir / "out"
    out_dir.mkdir(parents=True, exist_ok=True)

    raw_js = chal_path.read_text(encoding="utf-8")
    marker = "conds=["
    start = raw_js.index(marker) + len(marker)
    end = raw_js.index("];return conds", start)
    raw_conds = raw_js[start:end].split(",")

    records: list[dict] = []
    comp_var_hist: dict[int, int] = {}
    mod_counts = {1024: 0, 2048: 0}
    raw_lens: list[int] = []

    for cid, raw_cond in enumerate(raw_conds):
        raw_lens.append(len(raw_cond))
        lhs_raw, rhs_raw = raw_cond.split("==")
        lhs_comps = group_connected_components(lhs_raw)
        rhs_comps = group_connected_components(rhs_raw)
        for comp in lhs_comps + rhs_comps:
            nvars = len(comp["vars"])
            comp_var_hist[nvars] = comp_var_hist.get(nvars, 0) + 1
            if comp["modulus"] is not None:
                mod_counts[comp["modulus"]] += 1
        records.append(
            {
                "id": cid,
                "raw_len": len(raw_cond),
                "lhs_components": lhs_comps,
                "rhs_components": rhs_comps,
            }
        )

    out_path = out_dir / "conditions.json"
    out_path.write_text(json.dumps(records), encoding="utf-8")

    # Show one clean raw -> normalized component mapping for manual evidence capture.
    sample_raw_term = split_top_level_plus(raw_conds[0].split("==")[0])[0]
    sample_norm_comp = records[0]["lhs_components"][0]
    mod_sample = next(c for c in records[0]["rhs_components"] if c["modulus"] is not None)

    print("=== Bloatware 1950-Condition Extractor Summary ===")
    print(f"Total conditions extracted : {len(records)}")
    print(
        f"Raw condition char length  : min={min(raw_lens)}, "
        f"median={int(statistics.median(raw_lens))}, max={max(raw_lens)}"
    )
    print(f"Connected components / var : {dict(sorted(comp_var_hist.items()))}")
    print(
        f"Modular terms detected     : mod 1024 = {mod_counts[1024]}, "
        f"mod 2048 = {mod_counts[2048]}"
    )
    print(f"Output JSON artifact       : {out_path} ({out_path.stat().st_size:,} bytes)")
    print("\n--- Sample Component (Condition 0) ---")
    print(f"Raw JS term      : {sample_raw_term}")
    print(f"Normalized comp  : {sample_norm_comp['expr']}  (vars={sample_norm_comp['vars']})")
    print(
        f"Modular comp ex. : vars={mod_sample['vars']}, mod={mod_sample['modulus']}, "
        f"len={len(mod_sample['expr'])} chars"
    )


if __name__ == "__main__":
    main()
