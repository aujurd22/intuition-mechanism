"""P283 perturbation test.

Tampers with one claim-bearing compact decision (gate_precision 1.0 -> 0.0) and
requires verify/p283_indep.py to reject the log. A recompute that merely
re-stated the registry row would still pass.

Run:  python verify/p283_perturb.py
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = os.path.join(ROOT, "p282_distill.jsonl")
INDEP = os.path.join(ROOT, "verify", "p283_indep.py")

rows = [json.loads(line) for line in open(LOG, encoding="utf-8") if line.strip()]

base = subprocess.run([sys.executable, INDEP], capture_output=True, text=True, cwd=ROOT)
if base.returncode != 0:
    print("P283 PERTURB: FAIL — untampered recompute does not pass")
    print(base.stdout)
    sys.exit(1)

target = next(r for r in rows if r.get("mode") == "compact" and r.get("claims"))
before = target.get("gate_precision")
target["gate_precision"] = 0.0

with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False,
                                 encoding="utf-8") as fh:
    for r in rows:
        fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    tampered = fh.name

try:
    run = subprocess.run([sys.executable, INDEP, tampered],
                         capture_output=True, text=True, cwd=ROOT)
finally:
    os.unlink(tampered)

print(f"perturbation: a claim-bearing compact decision gate_precision {before} -> 0.0")
print(f"tampered recompute exit code: {run.returncode}")
print("\n".join(run.stdout.strip().splitlines()[-3:]))

if run.returncode == 0 or "FAIL" not in run.stdout:
    print("P283 PERTURB: FAIL — the recompute accepted a tampered log")
    sys.exit(1)
print("P283 PERTURB: PASS — the recompute rejects the tampered log")
