"""P285 perturbation test.

The P285 recompute cross-checks the run report against the raw audit log. This
test removes three action-less (refuted) records from a copy of the audit log,
which must break the agreement. A recompute that only read the report would
still pass.

Run:  python verify/p285_perturb.py
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AUDIT = os.path.join(ROOT, "fastuse", "fastuse_audit.jsonl")
INDEP = os.path.join(ROOT, "verify", "p285_indep.py")

rows = [json.loads(line) for line in open(AUDIT, encoding="utf-8") if line.strip()]

base = subprocess.run([sys.executable, INDEP], capture_output=True, text=True, cwd=ROOT)
if base.returncode != 0:
    print("P285 PERTURB: FAIL — untampered recompute does not pass")
    print(base.stdout)
    sys.exit(1)

kept, dropped = [], 0
for r in rows:
    if not r.get("action") and dropped < 3:
        dropped += 1
        continue
    kept.append(r)

with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False,
                                 encoding="utf-8") as fh:
    for r in kept:
        fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    tampered = fh.name

try:
    run = subprocess.run([sys.executable, INDEP, tampered],
                         capture_output=True, text=True, cwd=ROOT)
finally:
    os.unlink(tampered)

print(f"perturbation: dropped {dropped} action-less (refuted) audit records")
print(f"tampered recompute exit code: {run.returncode}")
print("\n".join(run.stdout.strip().splitlines()[-3:]))

if run.returncode == 0 or "FAIL" not in run.stdout:
    print("P285 PERTURB: FAIL — the recompute accepted a tampered audit log")
    sys.exit(1)
print("P285 PERTURB: PASS — the recompute rejects the tampered audit log")
