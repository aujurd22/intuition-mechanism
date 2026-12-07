"""P282 independent recompute.

Deliberately does NOT import p282_fastuse.py or p282_mech.py. It reads the raw
per-step log (p282_mech.jsonl) and recomputes every number the registry row and
p282_mech_final.json state, then reports the largest absolute disagreement.

Run:  python verify/p282_indep.py        (exit 1 if any disagreement exceeds tol)
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# argv[1] overrides the log path so verify/p282_perturb.py can feed a tampered
# copy and confirm this script actually rejects it.
LOG = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "p282_mech.jsonl")
FINAL = os.path.join(ROOT, "p282_mech_final.json")
# p282_mech_final.json stores gate_mean_prec rounded to 3 decimals (0.846), so the
# exact recomputation 11/13 = 0.846154 differs by 1.5e-4 by construction. The
# tolerance is the rounding granularity, not a fudge factor.
TOL = 5e-4

rows = [json.loads(line) for line in open(LOG, encoding="utf-8") if line.strip()]
final = json.load(open(FINAL, encoding="utf-8"))

prec = [r["gate_prec"] for r in rows]
toks = [r["state_tokens"] for r in rows]
lats = [r["latency_ms"] for r in rows]

recomputed = {
    "steps": len(rows),
    "gate_mean_prec": sum(prec) / len(prec),
    "gate_precisions": prec,
    "state_tokens": sum(toks),
    "state_tokens_mean": sum(toks) / len(toks),
    "latencies_ms": lats,
    "all_ok": all(r["ok"] for r in rows),
}

# what p282_mech_final.json claims
claimed = {
    "steps": final["steps"],
    "gate_mean_prec": final["gate_mean_prec"],
    "gate_precisions": final["gate_precisions"],
    "state_tokens": final["state_tokens"],
    "state_tokens_mean": final["state_tokens_mean"],
    "latencies_ms": final["latencies_ms"],
    "all_ok": len(final["fail"]) == 0,
}

# what the registry row states in prose (checked here so a prose number cannot
# drift away from the artifact unnoticed)
row_claims = {
    "13 scripted actions": len(rows) == 13,
    "gate mean precision 0.846": abs(recomputed["gate_mean_prec"] - 0.846) < 5e-4,
    "state tokens 10-61 per step": (min(toks), max(toks)) == (10, 61),
    "state tokens mean 43": abs(recomputed["state_tokens_mean"] - 43.0) < 1e-9,
    "latency mean ~266ms (257-281)": abs(sum(lats) / len(lats) - 266.08) < 0.05
                                     and (min(lats), max(lats)) == (257, 281),
    "workflow complete": final["workflow_complete"] is True,
}

diffs, diffs_all = [], []
for key, got in recomputed.items():
    want = claimed[key]
    if isinstance(got, list):
        if got != want:
            diffs.append((key, "list mismatch"))
    elif isinstance(got, bool):
        if got != want:
            diffs.append((key, f"{got} vs {want}"))
    else:
        d = abs(got - want)
        diffs_all.append((key, d))
        if d > TOL:
            diffs.append((key, d))

max_abs = max([d for _, d in diffs_all if isinstance(d, float)], default=0.0)

print(f"rows in log: {len(rows)}")
print(f"gate mean precision: recomputed {recomputed['gate_mean_prec']:.6f} "
      f"vs final {claimed['gate_mean_prec']}")
print(f"state tokens: min {min(toks)} max {max(toks)} mean "
      f"{recomputed['state_tokens_mean']:.1f} sum {sum(toks)}")
print(f"latency ms: min {min(lats)} max {max(lats)} mean {sum(lats)/len(lats):.2f}")
print(f"all steps ok: {recomputed['all_ok']}")
print("registry-row prose claims:")
for name, ok in row_claims.items():
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
print(f"max |diff| vs p282_mech_final.json: {max_abs:.3e} (tolerance {TOL:.0e})")

failed = [k for k, v in row_claims.items() if not v] + [k for k, _ in diffs]
if failed:
    print(f"P282 INDEP: FAIL — {failed}")
    sys.exit(1)
print("P282 INDEP: PASS")
