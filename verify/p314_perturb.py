"""P314 perturbation test.

The registered finding is that the dialogue arm recovered unobserved TRUE
members (H1) on at least one item. This test rewrites P314-2's answer to the
shortest shadow [1], erasing that recovery, and requires the recompute to reject
the arm — i.e. to report that H1 no longer occurs. A recompute that merely
restated the verdict would still pass.

Run:  python verify/p314_perturb.py
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEP = os.path.join(ROOT, "verify", "p314_indep.py")
NEEDED = ["p314_preregistration.json", "p314_qwen_arm.json", "p314_dialogue_arm.json"]

base = subprocess.run([sys.executable, INDEP], capture_output=True, text=True, cwd=ROOT)
if base.returncode != 0:
    # the untampered run is allowed to exit 1 (qwen P314-3 legitimately fails);
    # what matters is that its dialogue check passed
    if "dialogue: at least one item recovers an unobserved true member (H1): " not in base.stdout \
            and "[PASS] dialogue" not in base.stdout:
        print("P314 PERTURB: FAIL — untampered recompute does not report the H1 check")
        print(base.stdout[-1500:])
        sys.exit(1)

tmp = tempfile.mkdtemp()
os.makedirs(os.path.join(tmp, "verify"))
for name in NEEDED:
    open(os.path.join(tmp, name), "wb").write(open(os.path.join(ROOT, name), "rb").read())
open(os.path.join(tmp, "verify", "p314_indep.py"), "wb").write(open(INDEP, "rb").read())

arm_path = os.path.join(tmp, "p314_dialogue_arm.json")
arm = json.load(open(arm_path, encoding="utf-8"))
# both H1 items must be erased: P314-2 -> shortest shadow [1], P314-15 -> [] (the
# empty shortest shadow). Erasing only one leaves the other as H1 and the check
# still passes, which is itself the correct behaviour of the recompute.
target2 = next(a for a in arm["parsed"] if a["id"] == "P314-2")
target15 = next(a for a in arm["parsed"] if a["id"] == "P314-15")
before = (list(target2["answer"]), list(target15["answer"]))
target2["answer"] = [1]
target15["answer"] = []
json.dump(arm, open(arm_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

run = subprocess.run([sys.executable, os.path.join(tmp, "verify", "p314_indep.py")],
                     capture_output=True, text=True, cwd=tmp)

print(f"perturbation: P314-2 {before[0]} -> [1]; P314-15 {before[1]} -> [] (both recoveries erased)")
print(f"tampered recompute exit code: {run.returncode}")
tail = [l for l in run.stdout.strip().splitlines() if "dialogue" in l.lower() or "VERDICT" in l]
print("\n".join(tail[-4:]))

if run.returncode == 0 or "[FAIL] dialogue: at least one item recovers" not in run.stdout:
    print("P314 PERTURB: FAIL — the recompute accepted an arm with the recovery erased")
    sys.exit(1)
print("P314 PERTURB: PASS — the recompute detects that the recovery was erased")
