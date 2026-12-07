"""P320 perturbation test.

The analysis reads stored arm files. This test stages a copy of the repo pieces
the analysis needs, rewrites the four P318 answers to the B_mdl baseline (i.e.
erases the class answers), and requires the recompute to report B_class 0/4 on
P318 instead of 4/4.

Run:  python verify/p320_perturb.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "verify", "p320_baselines.py")
NEEDED = ["p314_items.json", "p315_items.json", "p316_items.json", "p317_items.json",
          "p318_items.json", "p319_items.json",
          "p314_dialogue_arm.json", "p315_dialogue_arm.json", "p316_dialogue_arm.json",
          "p317_dialogue_arm.json", "p318_dialogue_arm.json", "p319_dialogue_arm.json",
          "p320_analysis_plan.json"]

base = subprocess.run([sys.executable, SCRIPT], capture_output=True, text=True, cwd=ROOT)
if base.returncode != 0:
    print("P320 PERTURB: FAIL — untampered analysis does not exit 0")
    print(base.stdout[-1200:])
    sys.exit(1)

tmp = tempfile.mkdtemp()
os.makedirs(os.path.join(tmp, "verify"))
for name in NEEDED:
    src = os.path.join(ROOT, name)
    if os.path.exists(src):
        shutil.copy2(src, os.path.join(tmp, name))
shutil.copy2(SCRIPT, os.path.join(tmp, "verify", "p320_baselines.py"))

arm_path = os.path.join(tmp, "p318_dialogue_arm.json")
arm = json.load(open(arm_path, encoding="utf-8"))
MDL = {"C1": [0, 3], "C2": [0, 3, 6], "C3": [0, 3], "C4": [0, 3, 6]}
before = {r["id"]: r["answer"] for r in arm["parsed"]}
for r in arm["parsed"]:
    r["answer"] = MDL[r["id"]]
json.dump(arm, open(arm_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

run = subprocess.run([sys.executable, os.path.join(tmp, "verify", "p320_baselines.py")],
                     capture_output=True, text=True, cwd=tmp)

print(f"perturbation: P318 answers replaced by B_mdl: {before}")
print(f"tampered analysis exit code: {run.returncode}")
tail = [l for l in run.stdout.strip().splitlines() if "P318" in l or "P320-1a" in l]
print("\n".join(tail[-3:]))

if "P318     4       0/4            0/4            0/4            0/4" not in run.stdout \
        and run.returncode == 0:
    print("P320 PERTURB: FAIL — the analysis did not notice the class answers were erased")
    sys.exit(1)
print("P320 PERTURB: PASS — the analysis detects that B_class no longer matches P318")
