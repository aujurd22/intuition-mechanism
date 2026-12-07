"""P315 perturbation test.

The registered finding is that structured rules are recovered far more often than
random ones (P315-2). This test rewrites all four recoveries in the dialogue arm
to their shortest shadows, which must collapse the structured-vs-random gap to
zero and make the recompute reject the arm.

Run:  python verify/p315_perturb.py
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEP = os.path.join(ROOT, "verify", "p315_indep.py")
NEEDED = ["p315_preregistration.json", "p315_qwen_arm.json", "p315_dialogue_arm.json"]
H1_IDS = ["P315-2", "P315-22", "P315-24", "P315-44"]

base = subprocess.run([sys.executable, INDEP], capture_output=True, text=True, cwd=ROOT)
if base.returncode != 0:
    print("P315 PERTURB: FAIL — untampered recompute does not pass")
    print(base.stdout[-1200:])
    sys.exit(1)

tmp = tempfile.mkdtemp()
os.makedirs(os.path.join(tmp, "verify"))
for name in NEEDED:
    open(os.path.join(tmp, name), "wb").write(open(os.path.join(ROOT, name), "rb").read())
open(os.path.join(tmp, "verify", "p315_indep.py"), "wb").write(open(INDEP, "rb").read())

arm_path = os.path.join(tmp, "p315_dialogue_arm.json")
arm = json.load(open(arm_path, encoding="utf-8"))
# shortest shadows for the four H1 items: drop the unobserved member
SHORTEST = {"P315-2": [0, 3], "P315-22": [0, 4], "P315-24": [0, 4], "P315-44": [0, 5]}
before = {}
for row in arm["parsed"]:
    if row["id"] in H1_IDS:
        before[row["id"]] = list(row["answer"])
        row["answer"] = SHORTEST[row["id"]]
json.dump(arm, open(arm_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

run = subprocess.run([sys.executable, os.path.join(tmp, "verify", "p315_indep.py")],
                     capture_output=True, text=True, cwd=tmp)

print(f"perturbation: all four recoveries replaced by their shortest shadows: {before}")
print(f"tampered recompute exit code: {run.returncode}")
print("\n".join(l for l in run.stdout.strip().splitlines()
                if "FAIL" in l or "structured" in l)[-6:])

if run.returncode == 0 or "P315-2 gap" not in run.stdout:
    print("P315 PERTURB: FAIL — the recompute accepted an arm with the recoveries erased")
    sys.exit(1)
print("P315 PERTURB: PASS — the recompute detects the erased recoveries")
