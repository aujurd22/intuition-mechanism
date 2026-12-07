"""P283 independent recompute.

Does not import p282_operator.py / p282_daemon.py (the operator-driven pipeline).
Recomputes every countable claim the registry row makes about
p282_distill.jsonl and requires the numbers to still hold.

Run:  python verify/p283_indep.py [path-to-jsonl]
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "p282_distill.jsonl")

rows = [json.loads(line) for line in open(LOG, encoding="utf-8") if line.strip()]
compact = [r for r in rows if r.get("mode") == "compact"]
shot = [r for r in rows if r.get("mode") == "screenshot"]
compact_claims = [r for r in compact if r.get("claims")]
failed = [r for r in rows if r.get("ok") is False]
failed_shot = [r for r in failed if r.get("mode") == "screenshot"]

checks = {
    "68 records in total": len(rows) == 68,
    "13 compact + 55 screenshot": (len(compact), len(shot)) == (13, 55),
    "all 13 compact decisions ok": len(compact) == 13 and all(r["ok"] for r in compact),
    "6 compact decisions carry claims": len(compact_claims) == 6,
    "all 6 claim-bearing compact decisions gate=1.0":
        len(compact_claims) == 6 and all(r.get("gate_precision") == 1.0
                                         for r in compact_claims),
    "52 ok / 16 failed": (len(rows) - len(failed), len(failed)) == (52, 16),
    "all 16 failures are screenshot mode": len(failed_shot) == len(failed) == 16,
}

print(f"records: {len(rows)} (compact {len(compact)}, screenshot {len(shot)})")
print(f"compact ok: {sum(1 for r in compact if r['ok'])}/{len(compact)}; "
      f"claim-bearing: {len(compact_claims)}, all gate=1.0: "
      f"{all(r.get('gate_precision') == 1.0 for r in compact_claims)}")
print(f"failures: {len(failed)} (screenshot {len(failed_shot)})")
for name, ok in checks.items():
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}")

bad = [k for k, v in checks.items() if not v]
if bad:
    print(f"P283 INDEP: FAIL — {bad}")
    sys.exit(1)
print("P283 INDEP: PASS")
