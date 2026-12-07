"""P317 perturbation test.

The finding is that the model's structural hypothesis is the whole residue class:
at s=3 (15/3=5) it answered all five members while the true rule has three, and
at s=5 (15/5=3) the class and the rule coincide, so it looked correct. This test
trims the two s=3 answers down to the true three members, which must destroy the
"only divisors recover, and s=3 overshoots" pattern.

Run:  python verify/p317_perturb.py
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEP = os.path.join(ROOT, "verify", "p317_indep.py")
NEEDED = ["p317_preregistration.json", "p317_qwen_arm.json", "p317_dialogue_arm.json"]

base = subprocess.run([sys.executable, INDEP], capture_output=True, text=True, cwd=ROOT)
if base.returncode != 0:
    print("P317 PERTURB: FAIL — untampered recompute does not pass")
    print(base.stdout[-1200:])
    sys.exit(1)

tmp = tempfile.mkdtemp()
os.makedirs(os.path.join(tmp, "verify"))
for name in NEEDED:
    open(os.path.join(tmp, name), "wb").write(open(os.path.join(ROOT, name), "rb").read())
open(os.path.join(tmp, "verify", "p317_indep.py"), "wb").write(open(INDEP, "rb").read())

arm_path = os.path.join(tmp, "p317_dialogue_arm.json")
arm = json.load(open(arm_path, encoding="utf-8"))
before = {}
for row in arm["parsed"]:
    if row["id"] in ("P317-3", "P317-4"):
        before[row["id"]] = list(row["answer"])
        row["answer"] = [0, 3, 6]  # trimmed to the true rule: strict, no overshoot
json.dump(arm, open(arm_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

run = subprocess.run([sys.executable, os.path.join(tmp, "verify", "p317_indep.py")],
                     capture_output=True, text=True, cwd=tmp)

print(f"perturbation: s=3 answers trimmed to the true rule: {before}")
print(f"tampered recompute exit code: {run.returncode}")
print("\n".join(l for l in run.stdout.strip().splitlines() if "FAIL" in l)[-4:])

if run.returncode == 0 or "overshoot" not in run.stdout:
    print("P317 PERTURB: FAIL — the recompute accepted an arm with the over-extension removed")
    sys.exit(1)
print("P317 PERTURB: PASS — the recompute detects that the over-extension is gone")
