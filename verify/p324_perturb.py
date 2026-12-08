"""P324 perturbation test.

The finding is that the model takes the SHORTER description in each domain, which
means broad in LETTER/LENGTH and narrow in SUFFIX. This test rewrites the SUFFIX
answer to the broad standard (adding the -ed words), which must break the
"exactly 2 of 3 domains take broad" and the cross-arm agreement checks.

Run:  python verify/p324_perturb.py
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEP = os.path.join(ROOT, "verify", "p324_indep.py")
NEEDED = ["p324_items.json", "p324_dialogue_arm.json", "p324_qwen4_arm.json"]

base = subprocess.run([sys.executable, INDEP], capture_output=True, text=True, cwd=ROOT)
if base.returncode != 0:
    print("P324 PERTURB: FAIL — untampered recompute does not pass")
    print(base.stdout[-1200:])
    sys.exit(1)

tmp = tempfile.mkdtemp()
os.makedirs(os.path.join(tmp, "verify"))
for name in NEEDED:
    open(os.path.join(tmp, name), "wb").write(open(os.path.join(ROOT, name), "rb").read())
open(os.path.join(tmp, "verify", "p324_indep.py"), "wb").write(open(INDEP, "rb").read())

path = os.path.join(tmp, "p324_dialogue_arm.json")
d = json.load(open(path, encoding="utf-8"))
before = None
for row in d["parsed"]:
    if row["id"] == "P324-SUFFIX":
        before = list(row["answer"])
        row["answer"] = ["walked", "jumped", "played", "opened", "closed", "eating", "reading"]
json.dump(d, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

run = subprocess.run([sys.executable, os.path.join(tmp, "verify", "p324_indep.py")],
                     capture_output=True, text=True, cwd=tmp)

print(f"perturbation: SUFFIX answered with the broad standard: {before}")
print(f"tampered recompute exit code: {run.returncode}")
print("\n".join(l for l in run.stdout.strip().splitlines() if "FAIL" in l)[-4:])

if run.returncode == 0 or "exactly 2 of 3" not in run.stdout:
    print("P324 PERTURB: FAIL — the recompute accepted a broad SUFFIX answer")
    sys.exit(1)
print("P324 PERTURB: PASS — the recompute detects that SUFFIX no longer takes the narrow side")
