"""P323 independent recompute.

Re-derives every number in the verdict from p323_qwen4_arm.json plus the
committed P317 items and dialogue answers: clean-class production by divisibility,
cross-family agreement, the modulus-mention flag, and the exact coincidence on
P317-1.

Run:  python verify/p323_indep.py
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
M = 15

arm = json.load(open(os.path.join(ROOT, "p323_qwen4_arm.json"), encoding="utf-8"))
rows = {r["id"]: r for r in arm["results"]}
items = {it["id"]: it for it in json.load(open(os.path.join(ROOT, "p317_items.json"), encoding="utf-8"))}
dial = {a["id"]: sorted(a["answer"]) for a in
        json.load(open(os.path.join(ROOT, "p317_dialogue_arm.json"), encoding="utf-8"))["parsed"]}


def observed_pos(it):
    return sorted({d["x"] % M for d in it["samples"] if d["label"] == 1})


def clean_class(it):
    pos = observed_pos(it)
    if len(pos) < 2:
        return pos
    g = min(pos[i + 1] - pos[i] for i in range(len(pos) - 1))
    return sorted({r for r in range(M) if (r - pos[0]) % g == 0})


PAT = re.compile(r"(mod(?:ulo)?\s*\(?\s*\d+|divisible by \d+|multiple[s]? of \d+|"
                 r"every \d+|step (?:size )?\d+|n\s*%\s*\d+)", re.I)

div_cells, ndiv_cells = [], []
agree, trace_n, empty_n = 0, 0, 0
for pid, it in items.items():
    r = rows[pid]
    cc = clean_class(it)
    is_cc = sorted(r["stated"]) == cc
    (div_cells if M % it["spacing"] == 0 else ndiv_cells).append(is_cc)
    if sorted(r["stated"]) == dial[pid]:
        agree += 1
    if PAT.search(r.get("reasoning") or ""):
        trace_n += 1
    if not r["stated"]:
        empty_n += 1

checks = {}
checks["10 cells present"] = len(rows) == 10
checks["divisible cells 4"] = len(div_cells) == 4
checks["nondivisible cells 6"] = len(ndiv_cells) == 6
checks["P323-2 PASSES: 0 of 6 non-divisible cells give a clean class"] = sum(ndiv_cells) == 0
checks["divisible cells give a clean class 3 of 4"] = sum(div_cells) == 3
checks["P323-1 FAILS as registered: s=3 is only 1 of 2"] = sum(
    1 for pid, it in items.items()
    if it["spacing"] == 3 and sorted(rows[pid]["stated"]) == clean_class(it)) == 1
checks["s=5 is 2 of 2 exact"] = sum(
    1 for pid, it in items.items()
    if it["spacing"] == 5 and sorted(rows[pid]["stated"]) == sorted(it["answer_full_rule"])) == 2
checks["P323-3 FAILS as registered: agreement 4 of 10"] = agree == 4
checks["P323-4 PASSES: trace names a modulus 10 of 10"] = trace_n == 10
checks["six empty answers"] = empty_n == 6
checks["P317-1 answer is identical to the dialogue arm"] = \
    sorted(rows["P317-1"]["stated"]) == dial["P317-1"]
checks["and that shared answer is exactly the residues that are not 1 mod 3"] = \
    sorted(rows["P317-1"]["stated"]) == [r for r in range(M) if r % 3 != 1]

print(f"divisible: {sum(div_cells)}/4 clean class; non-divisible: {sum(ndiv_cells)}/6;"
      f" agree {agree}/10; trace {trace_n}/10; empty {empty_n}/10")
print(f"P317-1 shared answer: {sorted(rows['P317-1']['stated'])}")
print()
for k, v in checks.items():
    print(f"  [{'PASS' if v else 'FAIL'}] {k}")

bad = [k for k, v in checks.items() if not v]
json.dump({"checks": checks, "divisible_clean": sum(div_cells),
           "nondivisible_clean": sum(ndiv_cells), "agree": agree,
           "trace": trace_n, "empty": empty_n},
          open(os.path.join(ROOT, "p323_indep_recompute.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
if bad:
    print(f"P323 INDEP: FAIL — {bad}")
    sys.exit(1)
print("P323 INDEP: PASS")
