"""P319 independent recompute.

Rebuilds the 3 one-positive cells from p319_preregistration.json, re-implements
the scoring (including the "forward half" near-miss flag for S3), and checks the
four registered predictions. Does not import p319_harness.

Run:  python verify/p319_indep.py
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRE = json.load(open(os.path.join(ROOT, "p319_preregistration.json"), encoding="utf-8"))

CELLS = {}
for c in PRE["design"]["cells"]:
    CELLS[c["id"]] = {"m": c["m"], "win": list(range(c["window"][0], c["window"][1] + 1)),
                      "pos": c["observed_positive"], "full": sorted(c["full_class"]),
                      "mod": c["modulus"]}


def one(cid, stated):
    it = CELLS[cid]
    st = sorted({int(v) for v in stated if 0 <= int(v) <= it["m"] - 1})
    pos, neg = set(it["pos"]), set(it["win"]) - set(it["pos"])
    fwd = sorted(r for r in it["full"] if r >= it["pos"][0])
    return {"stated": st, "size": len(st),
            "contains_observed": pos <= set(st),
            "consistent": not (set(st) & neg) and pos <= set(st),
            "is_full_class": st == it["full"],
            "is_forward_half": st == fwd and fwd != it["full"]}


def load(path, keyf):
    data = json.load(open(os.path.join(ROOT, path), encoding="utf-8"))
    if isinstance(data.get("answers"), dict):
        return {keyf(k): v for k, v in data["answers"].items()}
    return {keyf(a["id"]): a["answer"] for a in data["parsed"]}


norm = lambda k: k.replace("P319-", "")  # noqa: E731
d = load("p319_dialogue_arm.json", norm)
q = load("p319_qwen_arm.json", norm)

rd = {cid: one(cid, d[cid]) for cid in CELLS if cid in d}
rq = {cid: one(cid, q[cid]) for cid in CELLS if cid in q}

checks = {}
checks["dialogue answered all 3"] = len(rd) == 3
checks["qwen answered all 3"] = len(rq) == 3
checks["P319-1 PASSES (at most 1 of 3 exact full class)"] = sum(
    1 for r in rd.values() if r["is_full_class"]) <= 1
checks["P319-2 PASSES (every answer contains the observed positive)"] = all(
    r["contains_observed"] for r in rd.values())
checks["P319-3 PASSES (mean size <= 2)"] = (
    sum(r["size"] for r in rd.values()) / len(rd)) <= 2
checks["P319-4 PASSES (local arm 0 exact full class)"] = sum(
    1 for r in rq.values() if r["is_full_class"]) == 0
checks["dialogue answers are exactly the observed positive in all 3"] = all(
    r["stated"] == sorted(CELLS[cid]["pos"]) for cid, r in rd.items())
checks["local arm contradicts the labels on all 3 (records the failure mode)"] = all(
    not r["consistent"] for r in rq.values())
# premise: with one positive the hypothesis space is huge
checks["premise: each cell admits >= 1024 consistent rules"] = all(
    2 ** (it["m"] - len(it["win"])) >= 1024 for it in CELLS.values())

print("dialogue:", {k: (v["stated"], v["is_full_class"]) for k, v in rd.items()})
print("qwen    :", {k: (v["stated"], v["is_full_class"], v["consistent"]) for k, v in rq.items()})
print("mean dialogue size:", sum(r["size"] for r in rd.values()) / len(rd))
print()
for k, v in checks.items():
    print(f"  [{'PASS' if v else 'FAIL'}] {k}")

bad = [k for k, v in checks.items() if not v]
json.dump({"dialogue": rd, "qwen": rq, "checks": checks},
          open(os.path.join(ROOT, "p319_indep_recompute.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
if bad:
    print(f"P319 INDEP: FAIL — {bad}")
    sys.exit(1)
print("P319 INDEP: PASS")
