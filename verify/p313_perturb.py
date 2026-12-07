"""P313 perturbation test.

The audited fact is "the two arms share an identical error set". This test edits
one answer in the Qwen arm (id 4: correct e1 -> wrong e3), which must break both
the 2/6 hit rate and the shared-error-set equality. A recompute that merely
restated the conclusion would still pass.

Run:  python verify/p313_perturb.py
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEP = os.path.join(ROOT, "verify", "p313_indep.py")
QWEN = os.path.join(ROOT, "verify", "p313_qwen_arm.json")

base = subprocess.run([sys.executable, INDEP], capture_output=True, text=True, cwd=ROOT)
if base.returncode != 0:
    print("P313 PERTURB: FAIL — untampered recompute does not pass")
    print(base.stdout)
    sys.exit(1)

arm = json.load(open(QWEN, encoding="utf-8"))
target = next(a for a in arm["parsed"] if a["id"] == 4)
before = target["ref"]
target["ref"] = "e3" if before != "e3" else "e1"

# the recompute reads verify/p313_qwen_arm.json by fixed path, so the tampered
# copy is staged in a temp tree shaped like the repo
tmp = tempfile.mkdtemp()
os.makedirs(os.path.join(tmp, "verify"))
for name in ("p313_indep.py", "p313_blind.json", "p313_key.json", "p313_dialogue_arm.json"):
    src = os.path.join(ROOT, "verify", name)
    dst = os.path.join(tmp, "verify", name)
    open(dst, "wb").write(open(src, "rb").read())
json.dump(arm, open(os.path.join(tmp, "verify", "p313_qwen_arm.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)

run = subprocess.run([sys.executable, os.path.join(tmp, "verify", "p313_indep.py")],
                     capture_output=True, text=True, cwd=tmp)

print(f"perturbation: qwen id=4 ref {before} -> {target['ref']}")
print(f"tampered recompute exit code: {run.returncode}")
print("\n".join(run.stdout.strip().splitlines()[-4:]))

if run.returncode == 0 or "FAIL" not in run.stdout:
    print("P313 PERTURB: FAIL — the recompute accepted a tampered arm")
    sys.exit(1)
print("P313 PERTURB: PASS — the recompute rejects a tampered arm")
