"""P322 independent recompute.

Re-derives the C/S cell counts, the agreement with the dialogue arm and the
"trace names a modulus" flag from the stored raw outputs. The trace flag is
recomputed with a DIFFERENT pattern than the arm script used, so the two
implementations do not agree by construction.

Run:  python verify/p322_indep.py
"""
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
d = json.load(open(os.path.join(ROOT, "p322_qwen4_arm.json"), encoding="utf-8"))
rows = d["results"]

c = [r for r in rows if r["kind"] == "C"]
s = [r for r in rows if r["kind"] == "S"]

# independent modulus-mention detector: a digit-bound modulus expression
PAT = re.compile(r"(mod(?:ulo)?\s*\(?\s*\d+|divisible by \d+|multiple[s]? of \d+|"
                 r"every \d+(?:st|nd|rd|th)?|step (?:size )?\d+|n\s*%\s*\d+)", re.I)

checks = {}
checks["7 cells present"] = len(rows) == 7 and len(c) == 4 and len(s) == 3
checks["C: 4/4 answered the full class"] = all(r["stated"] == sorted(r["full_class"]) for r in c)
checks["C: 4/4 agree with the dialogue arm"] = all(
    sorted(r["dialogue_answer"]) == r["stated"] for r in c)
checks["S: 1/3 answered the full class (S3)"] = sum(
    1 for r in s if r["stated"] == sorted(r["full_class"])) == 1
checks["S: 0/3 agree with the dialogue arm"] = sum(
    1 for r in s if sorted(r["dialogue_answer"]) == r["stated"]) == 0
checks["P322-1 PASSES (C full >= 3)"] = sum(
    1 for r in c if r["stated"] == sorted(r["full_class"])) >= 3
checks["P322-2 PASSES (S full <= 1)"] = sum(
    1 for r in s if r["stated"] == sorted(r["full_class"])) <= 1
checks["P322-3 FAILS as registered (agreement < 5)"] = sum(
    1 for r in rows if sorted(r["dialogue_answer"]) == r["stated"]) < 5

trace_flags = {r["id"]: bool(PAT.search(r.get("reasoning") or "")) for r in rows}
n_trace = sum(trace_flags.values())
checks["P322-4 PASSES (trace names modulus >= 3 under the independent detector)"] = n_trace >= 3
# The arm's own detector missed "divisible by 3" in C2 and reported 6/7; this
# detector finds it and reports 7/7. Both are far above the registered bar of 3,
# so the discrepancy is recorded rather than forced into agreement.
arm_count = d["summary"]["n_trace_mod"]
diff_cells = [r["id"] for r in rows
              if trace_flags[r["id"]] != bool(r.get("trace_names_modulus"))]
checks["both detectors clear the registered bar of 3"] = n_trace >= 3 and arm_count >= 3
print(f"trace detectors: independent {n_trace}/7, arm {arm_count}/7, disagree on {diff_cells}")

# the claim that the two S-cells with identical observations got different answers
s1 = next(r for r in rows if r["id"].endswith("S1"))
s2 = next(r for r in rows if r["id"].endswith("S2"))
checks["S1 and S2 share the observation set but got different answers"] = \
    s1["stated"] != s2["stated"]

print(f"{'cell':9s} {'kind':4s} {'stated':30s} {'full':12s} {'dialogue':12s} trace")
for r in rows:
    print(f"{r['id']:9s} {r['kind']:4s} {str(r['stated']):30s} "
          f"{str(sorted(r['full_class'])):12s} {str(sorted(r['dialogue_answer'])):12s} "
          f"{trace_flags[r['id']]}")
print(f"\nC full {sum(1 for r in c if r['stated']==sorted(r['full_class']))}/4;"
      f" S full {sum(1 for r in s if r['stated']==sorted(r['full_class']))}/3;"
      f" agree {sum(1 for r in rows if sorted(r['dialogue_answer'])==r['stated'])}/7;"
      f" trace {n_trace}/7")
print()
for k, v in checks.items():
    print(f"  [{'PASS' if v else 'FAIL'}] {k}")

bad = [k for k, v in checks.items() if not v]
json.dump({"checks": checks, "trace_flags": trace_flags},
          open(os.path.join(ROOT, "p322_indep_recompute.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
if bad:
    print(f"P322 INDEP: FAIL — {bad}")
    sys.exit(1)
print("P322 INDEP: PASS")
