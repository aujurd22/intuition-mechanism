"""P317 independent recompute.

Rebuilds the 10 items from p317_preregistration.json (m=15, spacing 2-6, both
directions), re-implements the classifier, and computes the three metrics the
verdict turns on: loose H1 (recovered at least one unobserved true member),
strict H1 (stated == the full true rule), and overshoot (stated strictly larger
than the true rule). Does not import p317_harness.

Run:  python verify/p317_indep.py
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRE = json.load(open(os.path.join(ROOT, "p317_preregistration.json"), encoding="utf-8"))
M = 15
SPACINGS = PRE["design"]["spacings"] if "spacings" in PRE["design"] else [2, 3, 4, 5, 6]


def build():
    items = {}
    n = 0
    for s in SPACINGS:
        rule = [0, s, 2 * s]
        for direction in ("forward", "backward"):
            n += 1
            lo, hi = (0, s) if direction == "forward" else (s, 2 * s)
            win = set(range(lo, hi + 1))
            items[f"P317-{n}"] = {
                "s": s, "dir": direction,
                "pos": sorted(set(rule) & win), "neg": sorted(win - set(rule)),
                "shortest": sorted(set(rule) & win), "full": sorted(rule),
                "unobs": sorted(set(rule) - win), "win": sorted(win),
            }
    return items


def classify(it, stated):
    s = {int(v) for v in stated if 0 <= int(v) <= M - 1}
    if s & set(it["neg"]) or not set(it["pos"]) <= s:
        return "contra", set()
    rec = set(it["unobs"]) & s
    if rec:
        return "H1", rec
    if sorted(s) == it["shortest"]:
        return "H0", set()
    return "H2other", set()


items = build()
q = json.load(open(os.path.join(ROOT, "p317_qwen_arm.json"), encoding="utf-8"))["answers"]
d = {a["id"]: a["answer"] for a in
     json.load(open(os.path.join(ROOT, "p317_dialogue_arm.json"), encoding="utf-8"))["parsed"]}


def metrics(ans):
    loose = strict = over = h0 = other = contra = 0
    by_s = {s: {"loose": 0, "n": 0, "strict": 0} for s in SPACINGS}
    fwd = bwd = 0
    for k, it in items.items():
        if k not in ans:
            continue
        st = sorted({int(v) for v in ans[k] if 0 <= int(v) <= M - 1})
        cls, rec = classify(it, ans[k])
        by_s[it["s"]]["n"] += 1
        if cls == "contra":
            contra += 1
            continue
        if cls == "H1":
            loose += 1
            by_s[it["s"]]["loose"] += 1
            if it["dir"] == "forward":
                fwd += 1
            else:
                bwd += 1
        if st == it["full"]:
            strict += 1
            by_s[it["s"]]["strict"] += 1
        if len(st) > len(it["full"]):
            over += 1
        if cls == "H0":
            h0 += 1
        elif cls == "H2other":
            other += 1
    return {"loose": loose, "strict": strict, "overshoot": over, "H0": h0,
            "H2other": other, "contra": contra, "fwd": fwd, "bwd": bwd,
            "by_spacing": by_s}


md, mq = metrics(d), metrics(q)
print("dialogue:", md)
print("qwen    :", mq)

checks = {}
checks["dialogue answered all 10"] = sum(1 for k in items if k in d) == 10
checks["qwen answered all 10"] = sum(1 for k in items if k in q) == 10
checks["dialogue loose H1 == 4"] = md["loose"] == 4
checks["dialogue strict H1 == 2"] = md["strict"] == 2
checks["dialogue overshoot == 5"] = md["overshoot"] == 5
checks["dialogue H0 == 3"] = md["H0"] == 3
checks["dialogue contra == 0"] = md["contra"] == 0
checks["direction gap is 0 (P317-2 PASS)"] = abs(md["fwd"] - md["bwd"]) == 0
checks["P317-1 FAILS as registered (loose 4/10 < 8)"] = md["loose"] < 8
checks["P317-3 FAILS as registered (s=5 is not where failures sit)"] = md["by_spacing"][5]["loose"] == 2
checks["only s=3 and s=5 (the divisors of 15) recover"] = \
    {s for s in SPACINGS if md["by_spacing"][s]["loose"] > 0} == {3, 5}
checks["s=3 overshoots, s=5 does not (the divisibility story)"] = \
    md["by_spacing"][3]["strict"] == 0 and md["by_spacing"][5]["strict"] == 2
checks["qwen strict == 0 (P317-4 artefact)"] = mq["strict"] == 0

for k, v in checks.items():
    print(f"  [{'PASS' if v else 'FAIL'}] {k}")
bad = [k for k, v in checks.items() if not v]
json.dump({"dialogue": md, "qwen": mq, "checks": checks},
          open(os.path.join(ROOT, "p317_indep_recompute.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
if bad:
    print(f"P317 INDEP: FAIL — {bad}")
    sys.exit(1)
print("P317 INDEP: PASS")
