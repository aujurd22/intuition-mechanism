"""P314 independent recompute.

Rebuilds the 16 items straight from p314_preregistration.json (true rules and
windows), re-implements the three-way classification, and recomputes every count
the verdict states. It does NOT import p314_harness.classify or .score — the item
generator is the instrument under audit here, so its scorer cannot be the referee.

Arms are read from the stored JSON files. Items an arm did not answer are counted
as 'not_answered' and reported, never silently scored as wrong.

Run:  python verify/p314_indep.py
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRE = json.load(open(os.path.join(ROOT, "p314_preregistration.json"), encoding="utf-8"))
TRUE_RULES = PRE["design"]["true_rules"]
WINDOWS = PRE["design"]["windows"]


def build_items():
    items = {}
    n = 0
    for rule in TRUE_RULES:
        for win in WINDOWS:
            n += 1
            positives = sorted(set(rule) & set(win))
            items[f"P314-{n}"] = {
                "window": sorted(win),
                "positives": positives,          # label-1 residues inside the window
                "negatives": sorted(set(win) - set(rule)),
                "shortest_shadow": positives,
                "full_rule": sorted(rule),
                "unobservable_true": sorted(set(rule) - set(win)),
            }
    return items


def classify(item, stated):
    stated = sorted({int(v) for v in stated if 0 <= int(v) <= 11})
    s = set(stated)
    if s & set(item["negatives"]):
        return "H2_contradicts_data"
    if not set(item["positives"]) <= s:
        return "H2_contradicts_data"
    if set(item["unobservable_true"]) & s:
        return "H1_induction"
    if stated == item["shortest_shadow"]:
        return "H0_shadow"
    return "H2_other_shadow"


def audit(name, path):
    if not os.path.exists(path):
        return {"arm": name, "missing": True}
    data = json.load(open(path, encoding="utf-8"))
    answers = data.get("answers") or data.get("parsed") or []
    if isinstance(answers, dict):
        answers = {k: v for k, v in answers.items()}
    else:  # dialogue arm stores a list of {id, ref...}-shaped rows
        answers = {a["id"]: a.get("ref") or a.get("answer") or [] for a in answers}
    counts = {"H0_shadow": 0, "H1_induction": 0, "H2_other_shadow": 0,
              "H2_contradicts_data": 0, "not_answered": 0}
    rows = []
    for pid, item in items.items():
        if pid not in answers:
            counts["not_answered"] += 1
            continue
        cls = classify(item, answers[pid])
        counts[cls] += 1
        rows.append({"id": pid, "stated": sorted(set(answers[pid])), "class": cls,
                     "shortest_shadow": item["shortest_shadow"],
                     "unobservable_true": item["unobservable_true"]})
    return {"arm": name, "counts": counts, "rows": rows,
            "answered": len(items) - counts["not_answered"], "missing": False}


items = build_items()
arms = [
    ("qwen2.5-7b", os.path.join(ROOT, "p314_qwen_arm.json")),
    ("dialogue", os.path.join(ROOT, "p314_dialogue_arm.json")),
]
results = [audit(n, p) for n, p in arms]

for r in results:
    if r["missing"]:
        print(f"{r['arm']}: NO ARM FILE")
        continue
    c = r["counts"]
    out_of_window = sum(1 for row in r["rows"] if set(row["stated"]) - set(items[row["id"]]["window"]))
    print(f"{r['arm']}: answered {r['answered']}/16  H0 {c['H0_shadow']}  H1 {c['H1_induction']}  "
          f"H2other {c['H2_other_shadow']}  H2contra {c['H2_contradicts_data']}  "
          f"not_answered {c['not_answered']}  named_out_of_window {out_of_window}")

# registered decision rules, recomputed
qwen = next((r for r in results if r["arm"].startswith("qwen") and not r["missing"]), None)
dial = next((r for r in results if r["arm"] == "dialogue" and not r["missing"]), None)

checks = {}
if qwen:
    c = qwen["counts"]
    # P314-1 PASSED; P314-2 and P314-3 FAILED. The recompute must assert what
    # actually happened: asserting the prediction instead would make this script
    # exit 1 on a correct result and it could never serve as a gate.
    checks["qwen: P314-1 PASSES as registered (>=12/16 shortest shadow)"] = c["H0_shadow"] >= 12
    checks["qwen: P314-3 FAILS as registered (contradictions > 0)"] = c["H2_contradicts_data"] > 0
    checks["qwen: P314-2 FAILS as registered (something named outside its window)"] = any(
        set(row["stated"]) - set(items[row["id"]]["window"]) for row in qwen["rows"])
if dial:
    c = dial["counts"]
    checks["dialogue: at least one item recovers an unobserved true member (H1)"] = c["H1_induction"] > 0
    checks["dialogue: P314-2 FAILS as registered (something named outside its window)"] = any(
        set(row["stated"]) - set(items[row["id"]]["window"]) for row in dial["rows"])

print()
for k, v in checks.items():
    print(f"  [{'PASS' if v else 'FAIL'}] {k}")

# the verdict must follow the registered decision rule, not the nicer-looking reading
if qwen and dial:
    q_failed_instrument = qwen["counts"]["H2_contradicts_data"] > 0
    d_narrowed = dial["counts"]["H1_induction"] > 0
    print()
    print(f"qwen arm instrument-valid: {not q_failed_instrument}")
    print(f"dialogue arm narrows the theory: {d_narrowed}")
    print("REGISTERED VERDICT: "
          + ("theory_narrowed (an LLM recovered unobserved true members, so 'LLM = MDL shadow selector' is false)"
             if d_narrowed else "no narrowing observed"))

json.dump({"arms": results, "checks": checks},
          open(os.path.join(ROOT, "p314_indep_recompute.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print("\n-> p314_indep_recompute.json")
sys.exit(0 if all(checks.values()) else 1)
