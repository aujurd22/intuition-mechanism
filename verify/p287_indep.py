"""P287 independent recompute.

P287's verdict is "NO — screenshot+coordinate mode does not survive a real
multi-page workflow; compact state cleared the same workflow 13/13". The
countable part of that claim is the per-mode failure rate in p282_distill.jsonl.

What this CANNOT recompute: the classification of the screenshot failures into
three named classes (layout-shift mis-click / coordinate drift / cross-session
tab steal). That classification is a human diagnosis of a live desktop run and
has no mechanical criterion in the repo; it is declared as such in
verifications/p287.json rather than dressed up as a measurement.

Run:  python verify/p287_indep.py [path-to-jsonl]
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "p282_distill.jsonl")

rows = [json.loads(line) for line in open(LOG, encoding="utf-8") if line.strip()]
compact = [r for r in rows if r.get("mode") == "compact"]
shot = [r for r in rows if r.get("mode") == "screenshot"]

compact_fail = sum(1 for r in compact if r.get("ok") is False)
shot_fail = sum(1 for r in shot if r.get("ok") is False)
compact_rate = compact_fail / len(compact) if compact else float("nan")
shot_rate = shot_fail / len(shot) if shot else float("nan")

checks = {
    "compact cleared the workflow 13/13":
        len(compact) == 13 and compact_fail == 0,
    "screenshot mode has 55 records with 16 failures":
        (len(shot), shot_fail) == (55, 16),
    "screenshot failure rate 29.1%": abs(shot_rate - 16 / 55) < 1e-9,
    "verdict direction: compact failure rate < screenshot failure rate":
        compact_rate < shot_rate,
}

print(f"compact: {len(compact) - compact_fail}/{len(compact)} ok "
      f"(failure rate {compact_rate:.1%})")
print(f"screenshot: {len(shot) - shot_fail}/{len(shot)} ok "
      f"(failure rate {shot_rate:.1%})")
for name, ok in checks.items():
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}")

bad = [k for k, v in checks.items() if not v]
if bad:
    print(f"P287 INDEP: FAIL — {bad}")
    sys.exit(1)
print("P287 INDEP: PASS")
