"""P325: is the model's answer the minimum-description-length rule?

Enumerates every consistent rule of three kinds over the 7 P318/P319 cells,
computes its cost in bits under the scheme fixed in p325_preregistration.json,
and checks whether each arm's stored answer equals an argmin rule.

Run:  python p325_mdl.py
"""
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))


def log2(x):
    return math.log2(x) if x > 0 else 0.0


def build_candidates(m, pos, neg):
    """All rules of the three kinds that agree with the observations."""
    out = []
    # (a) residue classes
    for k in range(2, m + 1):
        for a in range(k):
            S = {r for r in range(m) if (r - a) % k == 0}
            if pos <= S and not (S & neg):
                out.append({"kind": "class", "k": k, "a": a, "b": None,
                            "bits": 2 + log2(k) + log2(a + 1), "ext": sorted(S)})
    # (b) truncated classes
    for k in range(2, m + 1):
        for a in range(k):
            for b in range(1, m):
                S = {r for r in range(m) if (r - a) % k == 0 and r < b}
                if pos <= S and not (S & neg):
                    out.append({"kind": "trunc", "k": k, "a": a, "b": b,
                                "bits": 2 + log2(k) + log2(a + 1) + log2(m),
                                "ext": sorted(S)})
    # (c) enumeration of the observed positives (the cheapest enumeration; any
    # larger one is strictly longer, any smaller one misses an observed positive)
    S = sorted(pos)
    out.append({"kind": "enum", "k": None, "a": None, "b": None,
                "bits": 2 + log2(len(S)) + len(S) * log2(m), "ext": S})
    return out


def load_cells():
    cells = []
    for name in ("p318_items.json", "p319_items.json"):
        for it in json.load(open(os.path.join(ROOT, name), encoding="utf-8")):
            m = it["m"]
            pos = sorted({d["x"] % m for d in it["samples"] if d["label"] == 1})
            neg = sorted({d["x"] % m for d in it["samples"] if d["label"] == 0})
            cells.append({"id": it["id"], "m": m, "pos": pos, "neg": neg,
                          "kind": "C" if it["id"].startswith("P318") else "S"})
    return cells


def load_arms():
    dia = {}
    for name, key in (("p318_dialogue_arm.json", None), ("p319_dialogue_arm.json", None)):
        for a in json.load(open(os.path.join(ROOT, name), encoding="utf-8"))["parsed"]:
            pid = a["id"] if a["id"].startswith("P3") else (
                "P318-" + a["id"] if name.startswith("p318") else "P319-" + a["id"])
            dia[pid] = sorted(a["answer"])
    qw = {}
    for r in json.load(open(os.path.join(ROOT, "p322_qwen4_arm.json"), encoding="utf-8"))["results"]:
        qw[r["id"]] = sorted(r["stated"])
    return {"dialogue": dia, "qwen4": qw}


cells = load_cells()
arms = load_arms()

rows = []
for c in cells:
    cands = build_candidates(c["m"], set(c["pos"]), set(c["neg"]))
    best = min(x["bits"] for x in cands)
    argmins = [x for x in cands if abs(x["bits"] - best) < 1e-9]
    arg_exts = {tuple(x["ext"]) for x in argmins}
    rec = {"id": c["id"], "m": c["m"], "pos": c["pos"], "neg": c["neg"], "kind": c["kind"],
           "n_candidates": len(cands), "best_bits": round(best, 2),
           "argmin_kinds": sorted({x["kind"] for x in argmins}),
           "argmin_ext": [list(e) for e in arg_exts],
           "argmin_params": [f"{x['kind']}(k={x['k']},a={x['a']},b={x['b']})" for x in argmins[:4]]}
    for arm in ("dialogue", "qwen4"):
        ans = tuple(arms[arm].get(c["id"], []))
        rec[arm] = {"answer": list(ans), "is_argmin": ans in arg_exts}
    rows.append(rec)
    print(f"{c['id']:9s} m={c['m']:2d} pos={str(c['pos']):16s} best={best:5.2f}b "
          f"argmin={'/'.join(rec['argmin_kinds']):12s}")
    for arm in ("dialogue", "qwen4"):
        mark = "✓" if rec[arm]["is_argmin"] else "✗"
        print(f"    {arm:9s} {str(rec[arm]['answer']):34s} {mark}")

C = [r for r in rows if r["kind"] == "C"]
S = [r for r in rows if r["kind"] == "S"]
summary = {
    "C_dialogue_argmin": sum(1 for r in C if r["dialogue"]["is_argmin"]),
    "C_qwen4_argmin": sum(1 for r in C if r["qwen4"]["is_argmin"]),
    "C_n": len(C),
    "S_dialogue_argmin": sum(1 for r in S if r["dialogue"]["is_argmin"]),
    "S_qwen4_argmin": sum(1 for r in S if r["qwen4"]["is_argmin"]),
    "S_n": len(S),
    "total_argmin": sum(1 for r in rows for a in ("dialogue", "qwen4") if r[a]["is_argmin"]),
    "total": 2 * len(rows),
}
json.dump({"date": "2026-12-08", "rows": rows, "summary": summary},
          open(os.path.join(ROOT, "p325_mdl_result.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print()
print(f"C cells: dialogue {summary['C_dialogue_argmin']}/{summary['C_n']}, "
      f"qwen4 {summary['C_qwen4_argmin']}/{summary['C_n']}")
print(f"S cells: dialogue {summary['S_dialogue_argmin']}/{summary['S_n']}, "
      f"qwen4 {summary['S_qwen4_argmin']}/{summary['S_n']}")
print(f"total argmin: {summary['total_argmin']}/{summary['total']}")
