"""P322 perturbation test.

The registered finding is that Qwen4 answers the full class on all four C-cells.
This test rewrites those four answers to their truncations, which must make the
recompute reject P322-1 and the cross-family agreement on C.

Run:  python verify/p322_perturb.py
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEP = os.path.join(ROOT, "verify", "p322_indep.py")
NEEDED = ["p322_qwen4_arm.json"]

base = subprocess.run([sys.executable, INDEP], capture_output=True, text=True, cwd=ROOT)
if base.returncode != 0:
    print("P322 PERTURB: FAIL — untampered recompute does not pass")
    print(base.stdout[-1000:])
    sys.exit(1)

tmp = tempfile.mkdtemp()
os.makedirs(os.path.join(tmp, "verify"))
for name in NEEDED:
    open(os.path.join(tmp, name), "wb").write(open(os.path.join(ROOT, name), "rb").read())
open(os.path.join(tmp, "verify", "p322_indep.py"), "wb").write(open(INDEP, "rb").read())

path = os.path.join(tmp, "p322_qwen4_arm.json")
d = json.load(open(path, encoding="utf-8"))
TRUNC = {"P318-C1": [0, 3], "P318-C2": [0, 3, 6], "P318-C3": [0, 3], "P318-C4": [0, 3, 6]}
before = {}
for r in d["results"]:
    if r["id"] in TRUNC:
        before[r["id"]] = list(r["stated"])
        r["stated"] = TRUNC[r["id"]]
json.dump(d, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

run = subprocess.run([sys.executable, os.path.join(tmp, "verify", "p322_indep.py")],
                     capture_output=True, text=True, cwd=tmp)

print(f"perturbation: the four C-cell answers replaced by their truncations: {before}")
print(f"tampered recompute exit code: {run.returncode}")
print("\n".join(l for l in run.stdout.strip().splitlines() if "FAIL" in l)[-4:])

if run.returncode == 0 or "P322-1" not in run.stdout:
    print("P322 PERTURB: FAIL — the recompute accepted an arm that answered the truncation")
    sys.exit(1)
print("P322 PERTURB: PASS — the recompute detects that the class answers are gone")
