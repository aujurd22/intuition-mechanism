"""P318 independent recompute.

Rebuilds the 4 cells from p318_preregistration.json (m, s, window, full class,
truncation), re-implements the dual scoring, and checks that the two standards
really are indistinguishable on the data shown — the premise of the whole design.
Does not import p318_harness.

Run:  python verify/p318_indep.py
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRE = json.load(open(os.path.join(ROOT, "p318_preregistration.json"), encoding="utf-8"))

CELLS = {}
for c in PRE["design"]["cells"]:
    CELLS[c["id"]] = {
        "m": c["m"], "s": c["s"], "win": list(range(c["window"][0], c["window"][1] + 1)),
        "full": sorted(c["full_class"]), "trunc": sorted(c["truncation"]),
    }


def observed(it):
    """positives/negatives visible in the window, derived from membership in the full class
    (identical to the truncation inside the window by construction)."""
    pos = sorted(r for r in it["win"] if r in it["full"])
    neg = sorted(r for r in it["win"] if r not in it["full"])
    return pos, neg


def score_one(cid, stated):
    it = CELLS[cid]
    st = sorted({int(v) for v in stated if 0 <= int(v) <= it["m"] - 1})
    pos, neg = observed(it)
    return {
        "stated": st,
        "consistent": not (set(st) & set(neg)) and set(pos) <= set(st),
        "is_full_class": st == it["full"],
        "contains_truncation": set(it["trunc"]) <= set(st),
        "is_truncation": st == it["trunc"],
        "size": len(st),
    }


def load(path, list_key):
    data = json.load(open(os.path.join(ROOT, path), encoding="utf-8"))
    # arms key their answers by the item id ("P318-C1"); this script keys cells by "C1"
    norm = lambda k: k.replace("P318-", "")  # noqa: E731
    if isinstance(data.get("answers"), dict):
        return {norm(k): v for k, v in data["answers"].items()}
    return {norm(a["id"]): a["answer"] for a in data[list_key]}


checks = {}

# premise check: on every cell the two standards agree inside the window
for cid, it in CELLS.items():
    pos, neg = observed(it)
    trunc_pos = sorted(r for r in it["win"] if r in it["trunc"])
    trunc_neg = sorted(r for r in it["win"] if r not in it["trunc"])
    checks[f"{cid}: full class and truncation agree inside the window"] = \
        (pos, neg) == (trunc_pos, trunc_neg)
    checks[f"{cid}: the truncation is a strict subset of the class"] = \
        set(it["trunc"]) < set(it["full"])

qd = load("p318_qwen_arm.json", "parsed") if os.path.exists(
    os.path.join(ROOT, "p318_qwen_arm.json")) else None
dd = load("p318_dialogue_arm.json", "parsed") if os.path.exists(
    os.path.join(ROOT, "p318_dialogue_arm.json")) else None

for name, ans in (("qwen", qd), ("dialogue", dd)):
    if ans is None:
        print(f"{name}: NO ARM FILE")
        continue
    rows = {cid: score_one(cid, ans[cid]) for cid in CELLS if cid in ans}
    print(f"{name}: " + " | ".join(
        f"{cid} {r['stated']} full={r['is_full_class']} trunc={r['is_truncation']}"
        for cid, r in rows.items()))
    if name == "dialogue":
        checks["dialogue answered all 4"] = len(rows) == 4
        checks["dialogue full class >= 3/4 (P318-1)"] = sum(
            1 for r in rows.values() if r["is_full_class"]) >= 3
        checks["dialogue contains truncation 4/4 (P318-2)"] = all(
            r["contains_truncation"] for r in rows.values())
        checks["C3 size > C1 size (P318-3)"] = rows["C3"]["size"] > rows["C1"]["size"]
        checks["dialogue consistent 4/4"] = all(r["consistent"] for r in rows.values())
    else:
        checks["qwen full class == 0 (P318-4)"] = sum(
            1 for r in rows.values() if r["is_full_class"]) == 0

print()
for k, v in checks.items():
    print(f"  [{'PASS' if v else 'FAIL'}] {k}")

bad = [k for k, v in checks.items() if not v]
if bad:
    print(f"P318 INDEP: FAIL — {bad}")
    sys.exit(1)
print("P318 INDEP: PASS")
