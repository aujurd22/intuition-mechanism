"""P321 independent recompute.

Reads the 12 stored samples (3 per P318 cell), rebuilds the full-class standard
from p318_preregistration.json, and checks the three registered predictions plus
the distribution shape. Does not import any harness.

Run:  python verify/p321_indep.py
"""
import collections
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRE318 = json.load(open(os.path.join(ROOT, "p318_preregistration.json"), encoding="utf-8"))
FULL = {c["id"]: sorted(c["full_class"]) for c in PRE318["design"]["cells"]}
TRUNC = {c["id"]: sorted(c["truncation"]) for c in PRE318["design"]["cells"]}

data = json.load(open(os.path.join(ROOT, "p321_samples.json"), encoding="utf-8"))
cells = data["cells"]

rows = {}
for cid, answers in cells.items():
    dist = collections.Counter(tuple(sorted(a)) for a in answers)
    n_full = sum(1 for a in answers if sorted(a) == FULL[cid])
    n_trunc = sum(1 for a in answers if sorted(a) == TRUNC[cid])
    rows[cid] = {"answers": [sorted(a) for a in answers], "distinct": len(dist),
                 "n_full": n_full, "n_trunc": n_trunc, "n": len(answers),
                 "dist": {str(list(k)): v for k, v in dist.items()}}

total_full = sum(r["n_full"] for r in rows.values())
total = sum(r["n"] for r in rows.values())
cells_with_majority = sum(1 for r in rows.values() if r["n_full"] * 2 > r["n"])
max_distinct = max(r["distinct"] for r in rows.values())

checks = {}
checks["12 runs across 4 cells"] = total == 12 and len(rows) == 4
checks["P321-1 PASSES (full class is the majority in >= 3 cells)"] = cells_with_majority >= 3
checks["P321-2 PASSES (>= 8 of 12 runs return the full class)"] = total_full >= 8
checks["P321-3 PASSES (no cell produced 3 distinct answers)"] = max_distinct < 3
checks["the truncation is never the answer"] = all(r["n_trunc"] == 0 for r in rows.values())

print(f"{'cell':5s} {'runs':>4s} {'full':>4s} {'trunc':>5s} {'distinct':>8s}  answers")
for cid in sorted(rows):
    r = rows[cid]
    print(f"{cid:5s} {r['n']:>4d} {r['n_full']:>4d} {r['n_trunc']:>5d} {r['distinct']:>8d}  {r['answers']}")
print(f"\ntotal full class: {total_full}/{total};  cells with a full-class majority: {cells_with_majority}/4;"
      f"  max distinct per cell: {max_distinct}")
print()
for k, v in checks.items():
    print(f"  [{'PASS' if v else 'FAIL'}] {k}")

bad = [k for k, v in checks.items() if not v]
json.dump({"rows": rows, "total_full": total_full, "total": total,
           "cells_with_majority": cells_with_majority, "checks": checks},
          open(os.path.join(ROOT, "p321_indep_recompute.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
if bad:
    print(f"P321 INDEP: FAIL — {bad}")
    sys.exit(1)
print("P321 INDEP: PASS")
