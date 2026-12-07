"""P282 perturbation test.

The point of an independent recompute is that it does not trust the summary
file. This test tampers with one per-step record and requires
verify/p282_indep.py to reject it. If the recompute simply echoed
p282_mech_final.json, the tampered run would still pass and this test would
fail.

Perturbation: step 5's gate_prec 1.0 -> 0.0, which must break both the
gate-mean-precision recomputation and the "13 scripted actions / 0.846"
consistency with p282_mech_final.json.

Run:  python verify/p282_perturb.py
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = os.path.join(ROOT, "p282_mech.jsonl")
INDEP = os.path.join(ROOT, "verify", "p282_indep.py")

rows = [json.loads(line) for line in open(LOG, encoding="utf-8") if line.strip()]

# sanity: the untampered log must pass, otherwise this test proves nothing
base = subprocess.run([sys.executable, INDEP], capture_output=True, text=True, cwd=ROOT)
if base.returncode != 0:
    print("P282 PERTURB: FAIL — the untampered recompute does not pass, so the "
          "perturbation test is meaningless")
    print(base.stdout)
    sys.exit(1)

target = next(r for r in rows if r["step"] == 5)
before = target["gate_prec"]
target["gate_prec"] = 0.0 if before != 0.0 else 1.0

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

print(f"perturbation: step 5 gate_prec {before} -> {target['gate_prec']}")
print(f"tampered recompute exit code: {run.returncode}")
print("tampered recompute tail:")
print("\n".join(run.stdout.strip().splitlines()[-4:]))

expected_fire = run.returncode != 0 and "FAIL" in run.stdout
if not expected_fire:
    print("P282 PERTURB: FAIL — the recompute accepted a tampered log")
    sys.exit(1)
print("P282 PERTURB: PASS — the recompute rejects the tampered log")
