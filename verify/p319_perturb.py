"""P319 perturbation test.

The finding is that ONE observed positive is not enough: none of the three cells
returned the full class. This test replaces two of the three answers with their
full class, which must push the count to 2/3 and make P319-1 fail.

Run:  python verify/p319_perturb.py
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEP = os.path.join(ROOT, "verify", "p319_indep.py")
NEEDED = ["p319_preregistration.json", "p319_qwen_arm.json", "p319_dialogue_arm.json"]

base = subprocess.run([sys.executable, INDEP], capture_output=True, text=True, cwd=ROOT)
if base.returncode != 0:
    print("P319 PERTURB: FAIL — untampered recompute does not pass")
    print(base.stdout[-1000:])
    sys.exit(1)

tmp = tempfile.mkdtemp()
os.makedirs(os.path.join(tmp, "verify"))
for name in NEEDED:
    open(os.path.join(tmp, name), "wb").write(open(os.path.join(ROOT, name), "rb").read())
open(os.path.join(tmp, "verify", "p319_indep.py"), "wb").write(open(INDEP, "rb").read())

arm_path = os.path.join(tmp, "p319_dialogue_arm.json")
arm = json.load(open(arm_path, encoding="utf-8"))
FULL = {"S1": [0, 4, 8], "S2": [0, 5, 10]}
before = {}
for row in arm["parsed"]:
    if row["id"] in FULL:
        before[row["id"]] = list(row["answer"])
        row["answer"] = FULL[row["id"]]
json.dump(arm, open(arm_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

run = subprocess.run([sys.executable, os.path.join(tmp, "verify", "p319_indep.py")],
                     capture_output=True, text=True, cwd=tmp)

print(f"perturbation: S1 and S2 answered with the full class instead: {before}")
print(f"tampered recompute exit code: {run.returncode}")
print("\n".join(l for l in run.stdout.strip().splitlines() if "FAIL" in l)[-4:])

if run.returncode == 0 or "P319-1" not in run.stdout:
    print("P319 PERTURB: FAIL — the recompute accepted a one-member recovery")
    sys.exit(1)
print("P319 PERTURB: PASS — the recompute detects that two cells recovered from one member")
