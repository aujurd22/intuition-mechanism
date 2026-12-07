"""P285 independent recompute.

Does not import fastuse/fastuse.py. It cross-checks two independent sources:
the archived run reports (fastuse/p285_*.json) and the raw audit log
(fastuse/fastuse_audit.jsonl). The report's refuted count must equal the number
of audit records that carry no action — if someone edits one side only, this
fails.

Run:  python verify/p285_indep.py [audit-jsonl]
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AUDIT = (sys.argv[1] if len(sys.argv) > 1
         else os.path.join(ROOT, "fastuse", "fastuse_audit.jsonl"))
REPORTS = ["fastuse/p285_diag.json", "fastuse/p285_diag2.json",
           "fastuse/p285_diag3.json", "fastuse/p285_local_report.json"]

reports = {}
for rel in REPORTS:
    reports[os.path.basename(rel)] = json.load(
        open(os.path.join(ROOT, rel), encoding="utf-8"))

main = reports["p285_local_report.json"]
audit = [json.loads(line) for line in open(AUDIT, encoding="utf-8") if line.strip()]
acted = [r for r in audit if r.get("action")]
refuted_rows = [r for r in audit if not r.get("action")]

steps = sorted(r["steps"] for r in reports.values())
checks = {
    "four archived reports, steps 6/7/15/60": steps == [6, 7, 15, 60],
    "main run 60 steps": main["steps"] == 60,
    "main run 1 of 8 sub-goals closed":
        (main["subgoals_done"], main["subgoals_total"]) == (1, 8),
    "main run actions_verified 60, unverified 0":
        (main["actions_verified"], main["actions_unverified"]) == (60, 0),
    "main run refuted 37": main["refuted"] == 37,
    "audit log has 60 acted records": len(acted) == 60,
    "audit log has 37 action-less (refuted) records": len(refuted_rows) == 37,
    "report refuted count == audit action-less count":
        main["refuted"] == len(refuted_rows),
    "report actions_verified == audit acted count":
        main["actions_verified"] == len(acted),
    "claim precisions length == steps":
        len(main["claim_precisions"]) == main["steps"],
    "refuted == count of 0.0 claim precisions":
        main["refuted"] == sum(1 for p in main["claim_precisions"] if p == 0.0),
}

print(f"reports: {[(k, v['steps']) for k, v in reports.items()]}")
print(f"main run: {main['steps']} steps, sub-goals "
      f"{main['subgoals_done']}/{main['subgoals_total']}, "
      f"refuted {main['refuted']}, verified {main['actions_verified']}")
print(f"audit log: {len(audit)} records = {len(acted)} acted + "
      f"{len(refuted_rows)} action-less")
for name, ok in checks.items():
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}")

bad = [k for k, v in checks.items() if not v]
if bad:
    print(f"P285 INDEP: FAIL — {bad}")
    sys.exit(1)
print("P285 INDEP: PASS")
