"""P325 perturbation test.

The finding is that both arms answer the argmin on all four C-cells. This test
rewrites one C-cell answer (C1) to its truncation, which is the LONGER rule under
the fixed coding, and requires the recompute to reject P325-1.

Run:  python verify/p325_perturb.py
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEP = os.path.join(ROOT, "verify", "p325_indep.py")
NEEDED = ["p318_items.json", "p319_items.json", "p318_dialogue_arm.json",
          "p319_dialogue_arm.json", "p322_qwen4_arm.json"]

base = subprocess.run([sys.executable, INDEP], capture_output=True, text=True, cwd=ROOT)
if base.returncode != 0:
    print("P325 PERTURB: FAIL — untampered recompute does not pass")
    print(base.stdout[-1200:])
    sys.exit(1)

tmp = tempfile.mkdtemp()
os.makedirs(os.path.join(tmp, "verify"))
for name in NEEDED:
    open(os.path.join(tmp, name), "wb").write(open(os.path.join(ROOT, name), "rb").read())
open(os.path.join(tmp, "verify", "p325_indep.py"), "wb").write(open(INDEP, "rb").read())

path = os.path.join(tmp, "p318_dialogue_arm.json")
d = json.load(open(path, encoding="utf-8"))
before = None
for row in d["parsed"]:
    if row["id"] in ("C1", "P318-C1"):
        before = list(row["answer"])
        row["answer"] = [0, 3, 6]  # the truncation: consistent, but log2(m) bits dearer
json.dump(d, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

run = subprocess.run([sys.executable, os.path.join(tmp, "verify", "p325_indep.py")],
                     capture_output=True, text=True, cwd=tmp)

print(f"perturbation: C1 answered with the truncation [0,3,6]: was {before}")
print(f"tampered recompute exit code: {run.returncode}")
print("\n".join(l for l in run.stdout.strip().splitlines() if "FAIL" in l)[-4:])

if run.returncode == 0 or "P325-1" not in run.stdout:
    print("P325 PERTURB: FAIL — the recompute accepted an answer that is not the argmin")
    sys.exit(1)
print("P325 PERTURB: PASS — the recompute detects a non-argmin answer")
