"""P324 independent recompute.

Re-derives every number from the stored arms: discriminating-word counts, the
agreed-word check, and which standard each arm took per domain. Uses its own
matching (case-insensitive, quote-stripped) rather than the harness scorer.

Run:  python verify/p324_indep.py
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
items = {it["id"]: it for it in json.load(open(os.path.join(ROOT, "p324_items.json"), encoding="utf-8"))}
dia = {a["id"]: a["answer"] for a in
       json.load(open(os.path.join(ROOT, "p324_dialogue_arm.json"), encoding="utf-8"))["parsed"]}
qw = json.load(open(os.path.join(ROOT, "p324_qwen4_arm.json"), encoding="utf-8"))["answers"]


def norm(ws):
    return {str(w).strip().lower().strip('"\'').strip(".,;:") for w in ws}


def one(it, ans):
    got = norm(ans)
    disc = sum(1 for w in it["discriminating"] if w in got)
    apos = sum(1 for w in it["agreed_pos"] if w in got)
    aneg = sum(1 for w in it["agreed_neg"] if w not in got)
    return {"disc": disc, "disc_n": len(it["discriminating"]),
            "apos": apos, "apos_n": len(it["agreed_pos"]),
            "aneg": aneg, "aneg_n": len(it["agreed_neg"])}


checks = {}
rows = {}
for name, ans in (("dialogue", dia), ("qwen4", qw)):
    rows[name] = {}
    for pid, it in items.items():
        r = one(it, ans[pid])
        rows[name][pid] = r
        checks[f"{name}/{pid}: agreed words all correct"] = (
            r["apos"] == r["apos_n"] and r["aneg"] == r["aneg_n"])
    tot = sum(r["disc"] for r in rows[name].values())
    dom = sum(1 for r in rows[name].values() if r["disc"] >= 4)
    rows[name]["_total_disc"] = tot
    rows[name]["_broad_domains"] = dom
    checks[f"{name}: P324-1/P324-4 broad majority on >= 2 domains"] = dom >= 2

checks["dialogue: exactly 2 of 3 domains take broad (LETTER, LENGTH)"] = \
    rows["dialogue"]["P324-LETTER"]["disc"] == 5 and rows["dialogue"]["P324-LENGTH"]["disc"] == 5 \
    and rows["dialogue"]["P324-SUFFIX"]["disc"] == 0
checks["qwen4: same side as dialogue in all 3 domains"] = all(
    (rows["qwen4"][p]["disc"] >= 4) == (rows["dialogue"][p]["disc"] >= 4) for p in items)
checks["P324-3: dialogue ratio is 2:1 (10 broad vs 5 narrow of 15)"] = \
    rows["dialogue"]["_total_disc"] == 10
checks["qwen4 missed exactly one discriminating word, 'goal'"] = \
    "goal" not in norm(qw["P324-LETTER"]) and rows["qwen4"]["P324-LETTER"]["disc"] == 4
checks["both arms reject every -ed word in SUFFIX"] = \
    all(w not in norm(dia["P324-SUFFIX"]) and w not in norm(qw["P324-SUFFIX"])
        for w in items["P324-SUFFIX"]["discriminating"])

print(f"{'domain':8s} {'dialogue':>12s} {'qwen4':>10s}")
for pid in items:
    a, b = rows["dialogue"][pid], rows["qwen4"][pid]
    print(f"{items[pid]['domain']:8s} {a['disc']}/{a['disc_n']:>10} {b['disc']}/{b['disc_n']:>8}")
print(f"totals: dialogue {rows['dialogue']['_total_disc']}/15, qwen4 {rows['qwen4']['_total_disc']}/15")
print()
for k, v in checks.items():
    print(f"  [{'PASS' if v else 'FAIL'}] {k}")

bad = [k for k, v in checks.items() if not v]
json.dump({"rows": rows, "checks": checks},
          open(os.path.join(ROOT, "p324_indep_recompute.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
if bad:
    print(f"P324 INDEP: FAIL — {bad}")
    sys.exit(1)
print("P324 INDEP: PASS")
