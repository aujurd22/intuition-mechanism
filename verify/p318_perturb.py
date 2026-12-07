"""P318 perturbation test.

The registered finding is that the model answers the FULL CLASS (size m/s) rather
than the truncation, and that the class size tracks m/s. This test replaces the
two m=15 answers with their truncation [0,3,6], which must break both the
"full class >= 3/4" count and the "C3 size > C1 size" monotonicity.

Run:  python verify/p318_perturb.py
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEP = os.path.join(ROOT, "verify", "p318_indep.py")
NEEDED = ["p318_preregistration.json", "p318_qwen_arm.json", "p318_dialogue_arm.json"]

base = subprocess.run([sys.executable, INDEP], capture_output=True, text=True, cwd=ROOT)
if base.returncode != 0:
    print("P318 PERTURB: FAIL — untampered recompute does not pass")
    print(base.stdout[-1200:])
    sys.exit(1)

tmp = tempfile.mkdtemp()
os.makedirs(os.path.join(tmp, "verify"))
for name in NEEDED:
    open(os.path.join(tmp, name), "wb").write(open(os.path.join(ROOT, name), "rb").read())
open(os.path.join(tmp, "verify", "p318_indep.py"), "wb").write(open(INDEP, "rb").read())

arm_path = os.path.join(tmp, "p318_dialogue_arm.json")
arm = json.load(open(arm_path, encoding="utf-8"))
before = {}
for row in arm["parsed"]:
    if row["id"] in ("C3", "C4", "P318-C3", "P318-C4"):  # arm may key by cell id or item id
        before[row["id"]] = list(row["answer"])
        row["answer"] = [0, 3, 6]  # the truncation: fits the data, shorter, not the class
json.dump(arm, open(arm_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

run = subprocess.run([sys.executable, os.path.join(tmp, "verify", "p318_indep.py")],
                     capture_output=True, text=True, cwd=tmp)

print(f"perturbation: the two m=15 answers replaced by the truncation: {before}")
print(f"tampered recompute exit code: {run.returncode}")
print("\n".join(l for l in run.stdout.strip().splitlines() if "FAIL" in l)[-4:])

if run.returncode == 0 or "P318-1" not in run.stdout:
    print("P318 PERTURB: FAIL — the recompute accepted an arm that answered the truncation")
    sys.exit(1)
print("P318 PERTURB: PASS — the recompute detects that the class answer is gone")
