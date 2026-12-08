"""P323 perturbation test.

The finding is that no non-divisible cell yields a clean residue class in either
family. This test rewrites two of those cells to their clean class, which must
make P323-2 fail.

Run:  python verify/p323_perturb.py
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEP = os.path.join(ROOT, "verify", "p323_indep.py")
NEEDED = ["p323_qwen4_arm.json", "p317_items.json", "p317_dialogue_arm.json"]

base = subprocess.run([sys.executable, INDEP], capture_output=True, text=True, cwd=ROOT)
if base.returncode != 0:
    print("P323 PERTURB: FAIL — untampered recompute does not pass")
    print(base.stdout[-1200:])
    sys.exit(1)

tmp = tempfile.mkdtemp()
os.makedirs(os.path.join(tmp, "verify"))
for name in NEEDED:
    open(os.path.join(tmp, name), "wb").write(open(os.path.join(ROOT, name), "rb").read())
open(os.path.join(tmp, "verify", "p323_indep.py"), "wb").write(open(INDEP, "rb").read())

path = os.path.join(tmp, "p323_qwen4_arm.json")
d = json.load(open(path, encoding="utf-8"))
# clean class for the s=4 forward and s=6 forward cells, per their observed gaps
FAKE = {"P317-5": [0, 4, 8, 12], "P317-9": [0, 6, 12]}
before = {}
for r in d["results"]:
    if r["id"] in FAKE:
        before[r["id"]] = list(r["stated"])
        r["stated"] = FAKE[r["id"]]
json.dump(d, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

run = subprocess.run([sys.executable, os.path.join(tmp, "verify", "p323_indep.py")],
                     capture_output=True, text=True, cwd=tmp)

print(f"perturbation: two non-divisible cells answered with their clean class: {before}")
print(f"tampered recompute exit code: {run.returncode}")
print("\n".join(l for l in run.stdout.strip().splitlines() if "FAIL" in l)[-4:])

if run.returncode == 0 or "P323-2" not in run.stdout:
    print("P323 PERTURB: FAIL — the recompute accepted a non-divisible cell that produced a class")
    sys.exit(1)
print("P323 PERTURB: PASS — the recompute detects a clean class on a non-divisible spacing")
