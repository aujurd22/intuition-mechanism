"""P321 perturbation test.

The finding is that the full class is the majority answer in all 4 cells. This
test rewrites every sample of C2 and C3 to the truncation, which must drop the
number of majority cells to 2 and make P321-1 fail.

Run:  python verify/p321_perturb.py
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEP = os.path.join(ROOT, "verify", "p321_indep.py")
NEEDED = ["p321_samples.json", "p318_preregistration.json"]

base = subprocess.run([sys.executable, INDEP], capture_output=True, text=True, cwd=ROOT)
if base.returncode != 0:
    print("P321 PERTURB: FAIL — untampered recompute does not pass")
    print(base.stdout[-1000:])
    sys.exit(1)

tmp = tempfile.mkdtemp()
os.makedirs(os.path.join(tmp, "verify"))
for name in NEEDED:
    open(os.path.join(tmp, name), "wb").write(open(os.path.join(ROOT, name), "rb").read())
open(os.path.join(tmp, "verify", "p321_indep.py"), "wb").write(open(INDEP, "rb").read())

path = os.path.join(tmp, "p321_samples.json")
data = json.load(open(path, encoding="utf-8"))
before = {c: [list(a) for a in data["cells"][c]] for c in ("C2", "C3")}
data["cells"]["C2"] = [[0, 3, 6]] * 3
data["cells"]["C3"] = [[0, 3, 6]] * 3
json.dump(data, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

run = subprocess.run([sys.executable, os.path.join(tmp, "verify", "p321_indep.py")],
                     capture_output=True, text=True, cwd=tmp)

print(f"perturbation: C2 and C3 answered with the truncation: {before}")
print(f"tampered recompute exit code: {run.returncode}")
print("\n".join(l for l in run.stdout.strip().splitlines() if "FAIL" in l or "total full" in l)[-4:])

if run.returncode == 0 or "P321-1" not in run.stdout:
    print("P321 PERTURB: FAIL — the recompute accepted an unstable arm")
    sys.exit(1)
print("P321 PERTURB: PASS — the recompute detects that the class majority is gone")
