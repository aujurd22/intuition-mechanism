"""P287 perturbation test.

Relabels three failing screenshot decisions as compact mode. That must flip the
verdict direction (compact would no longer be the clean arm) and make
verify/p287_indep.py reject the log.

Run:  python verify/p287_perturb.py
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = os.path.join(ROOT, "p282_distill.jsonl")
INDEP = os.path.join(ROOT, "verify", "p287_indep.py")

rows = [json.loads(line) for line in open(LOG, encoding="utf-8") if line.strip()]

base = subprocess.run([sys.executable, INDEP], capture_output=True, text=True, cwd=ROOT)
if base.returncode != 0:
    print("P287 PERTURB: FAIL — untampered recompute does not pass")
    print(base.stdout)
    sys.exit(1)

relabelled = 0
for r in rows:
    if r.get("mode") == "screenshot" and r.get("ok") is False and relabelled < 3:
        r["mode"] = "compact"
        relabelled += 1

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

print(f"perturbation: relabelled {relabelled} failing screenshot records as compact")
print(f"tampered recompute exit code: {run.returncode}")
print("\n".join(run.stdout.strip().splitlines()[-3:]))

if run.returncode == 0 or "FAIL" not in run.stdout:
    print("P287 PERTURB: FAIL — the recompute accepted a tampered log")
    sys.exit(1)
print("P287 PERTURB: PASS — the recompute rejects the tampered log")
