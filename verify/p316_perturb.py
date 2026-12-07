"""P316 perturbation test.

P316-1's whole content is that labelling residue 0 as N does not block the
completion (C1 == C3). This test rewrites the three C3 answers to their shortest
shadows, which must break that equality and make the recompute reject the arm.

Run:  python verify/p316_perturb.py
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEP = os.path.join(ROOT, "verify", "p316_indep.py")
NEEDED = ["p316_preregistration.json", "p316_qwen_arm.json", "p316_dialogue_arm.json"]
C3_IDS = ["P316-3", "P316-7", "P316-11"]

base = subprocess.run([sys.executable, INDEP], capture_output=True, text=True, cwd=ROOT)
if base.returncode != 0:
    print("P316 PERTURB: FAIL — untampered recompute does not pass")
    print(base.stdout[-1200:])
    sys.exit(1)

tmp = tempfile.mkdtemp()
os.makedirs(os.path.join(tmp, "verify"))
for name in NEEDED:
    open(os.path.join(tmp, name), "wb").write(open(os.path.join(ROOT, name), "rb").read())
open(os.path.join(tmp, "verify", "p316_indep.py"), "wb").write(open(INDEP, "rb").read())

arm_path = os.path.join(tmp, "p316_dialogue_arm.json")
arm = json.load(open(arm_path, encoding="utf-8"))
SHORTEST = {"P316-3": [1, 4], "P316-7": [1, 5], "P316-11": [1, 6]}
before = {}
for row in arm["parsed"]:
    if row["id"] in C3_IDS:
        before[row["id"]] = list(row["answer"])
        row["answer"] = SHORTEST[row["id"]]
json.dump(arm, open(arm_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

run = subprocess.run([sys.executable, os.path.join(tmp, "verify", "p316_indep.py")],
                     capture_output=True, text=True, cwd=tmp)

print(f"perturbation: C3 recoveries replaced by shortest shadows: {before}")
print(f"tampered recompute exit code: {run.returncode}")
print("\n".join(l for l in run.stdout.strip().splitlines() if "P316-1" in l or "C3" in l)[-4:])

if run.returncode == 0 or "P316-1 PASS" not in run.stdout:
    print("P316 PERTURB: FAIL — the recompute accepted an arm where C3 collapsed")
    sys.exit(1)
print("P316 PERTURB: PASS — the recompute detects that C1 == C3 no longer holds")
