"""P316 independent recompute.

Rebuilds the 12 items from p316_preregistration.json (rules and the hard-coded
window table), re-implements the classifier, and checks every number the verdict
states — including the registered FAILURE (P316-2). Does not import
p316_harness.classify or .score.

Run:  python verify/p316_indep.py
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRE = json.load(open(os.path.join(ROOT, "p316_preregistration.json"), encoding="utf-8"))
RULES = {}
for _k, _v in PRE["design"]["true_rules"].items():
    _m = int("".join(ch for ch in _k if ch.isdigit()))
    RULES[_m] = {"A": _v["A_contains_0"], "B": _v["B_excludes_0"]}
# windows are nailed down in the prereg's matched_by_construction string; restated
# here so the recompute does not depend on the harness's table
WINDOWS = {
    9:  {"C1": (0, 4), "C2": (3, 6), "C3": (0, 4), "C4": (4, 7)},
    12: {"C1": (0, 5), "C2": (4, 8), "C3": (0, 5), "C4": (5, 9)},
    15: {"C1": (0, 6), "C2": (5, 10), "C3": (0, 6), "C4": (6, 11)},
}
COND = {"C1": "A", "C2": "A", "C3": "B", "C4": "B"}


def build():
    items = {}
    n = 0
    for m in sorted(RULES):
        for c, rk in COND.items():
            n += 1
            rule = RULES[m][rk]
            lo, hi = WINDOWS[m][c]
            win = set(range(lo, hi + 1))
            items[f"P316-{n}"] = {
                "m": m, "cond": c,
                "pos": sorted(set(rule) & win), "neg": sorted(win - set(rule)),
                "shortest": sorted(set(rule) & win), "full": sorted(rule),
                "unobs": sorted(set(rule) - win),
                "width": len(win),
            }
    return items


def classify(it, stated):
    s = {int(v) for v in stated if 0 <= int(v) <= it["m"] - 1}
    if s & set(it["neg"]) or not set(it["pos"]) <= s:
        return "contra", set()
    rec = set(it["unobs"]) & s
    if rec:
        return "H1", rec
    if sorted(s) == it["shortest"]:
        return "H0", set()
    return "H2other", set()


items = build()
qd = json.load(open(os.path.join(ROOT, "p316_qwen_arm.json"), encoding="utf-8"))
dd = json.load(open(os.path.join(ROOT, "p316_dialogue_arm.json"), encoding="utf-8"))
q_ans = qd["answers"]
d_ans = {a["id"]: a["answer"] for a in dd["parsed"]}

def rates(ans):
    out = {}
    for c in COND:
        sub = [(k, it) for k, it in items.items() if it["cond"] == c and k in ans]
        if not sub:
            out[c] = None
            continue
        h1 = sum(1 for k, it in sub if classify(it, ans[k])[0] == "H1")
        out[c] = round(h1 / len(sub), 3)
    return out

rq, rd = rates(q_ans), rates(d_ans)
checks = {}
checks["dialogue answered all 12"] = len(d_ans) == 12
checks["qwen answered all 12"] = len(q_ans) == 12
checks["dialogue C1/C2/C3/C4 == 1.000/0.667/1.000/1.000"] = rd == {"C1": 1.0, "C2": 0.667, "C3": 1.0, "C4": 1.0}
checks["dialogue H1 total == 11"] = sum(
    1 for k, it in items.items() if classify(it, d_ans[k])[0] == "H1") == 11
checks["only P316-10 is not recovered"] = [
    k for k, it in sorted(items.items()) if classify(it, d_ans[k])[0] != "H1"] == ["P316-10"]
checks["dialogue contradiction rate 0"] = sum(
    1 for k, it in items.items() if classify(it, d_ans[k])[0] == "contra") == 0
checks["P316-1 PASS (|C1-C3| <= 0.25)"] = abs(rd["C1"] - rd["C3"]) <= 0.25
checks["P316-2 FAILS as registered (|C1-C2| > 0.25)"] = abs(rd["C1"] - rd["C2"]) > 0.25
checks["P316-3 PASS (C3 >= 0.50)"] = rd["C3"] >= 0.50
checks["qwen H1 total == 0"] = sum(
    1 for k, it in items.items() if classify(it, q_ans[k])[0] == "H1") == 0
checks["P316-4 PASS (qwen 0 recoveries)"] = checks["qwen H1 total == 0"]
# the design matching claims
checks["every item shows exactly 2 positives"] = all(len(it["pos"]) == 2 for it in items.values())
checks["C1 and C3 share a window (same width, same lo)"] = all(
    WINDOWS[m]["C1"] == WINDOWS[m]["C3"] for m in WINDOWS)
checks["C2 and C4 windows same width"] = all(
    WINDOWS[m]["C2"][1] - WINDOWS[m]["C2"][0] == WINDOWS[m]["C4"][1] - WINDOWS[m]["C4"][0]
    for m in WINDOWS)

print("qwen rates   :", rq)
print("dialogue rates:", rd)
print("dialogue H1 items:",
      [k for k, it in sorted(items.items()) if classify(it, d_ans[k])[0] == "H1"])
print("not recovered:", [k for k, it in sorted(items.items()) if classify(it, d_ans[k])[0] != "H1"])
print()
for k, v in checks.items():
    print(f"  [{'PASS' if v else 'FAIL'}] {k}")

bad = [k for k, v in checks.items() if not v]
json.dump({"checks": checks, "dialogue_rates": rd, "qwen_rates": rq},
          open(os.path.join(ROOT, "p316_indep_recompute.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
if bad:
    print(f"P316 INDEP: FAIL — {bad}")
    sys.exit(1)
print("P316 INDEP: PASS")
