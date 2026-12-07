"""P320: compare the stored LLM answers against four closed-form baselines.

No model is called. Every answer comes from the arm files already committed with
P314-P319; the baselines are defined in p320_analysis_plan.json and re-stated in
closed form here.

Run:  python verify/p320_baselines.py
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# the 5th field is the modulus to use when the item file does not carry one
EXPTS = [
    ("P314", "p314_items.json", "p314_dialogue_arm.json", lambda k: k, 12),
    ("P315", "p315_items.json", "p315_dialogue_arm.json", lambda k: k, None),
    ("P316", "p316_items.json", "p316_dialogue_arm.json", lambda k: k, None),
    ("P317", "p317_items.json", "p317_dialogue_arm.json", lambda k: k, 15),
    ("P318", "p318_items.json", "p318_dialogue_arm.json", lambda k: k if k.startswith("P318") else "P318-" + k, None),
    ("P319", "p319_items.json", "p319_dialogue_arm.json", lambda k: k if k.startswith("P319") else "P319-" + k, None),
]


def load_items(name, default_m=None):
    path = os.path.join(ROOT, name)
    if not os.path.exists(path):
        return {}
    data = json.load(open(path, encoding="utf-8"))
    out = {}
    for it in data:
        m = it.get("m") or default_m
        assert m, f"{it['id']} has no modulus and none was declared"
        out[it["id"]] = {"m": m, "samples": it["samples"]}
    return out


def load_answers(name, keyf):
    path = os.path.join(ROOT, name)
    if not os.path.exists(path):
        return {}
    data = json.load(open(path, encoding="utf-8"))
    if isinstance(data.get("answers"), dict):
        return {keyf(k): v for k, v in data["answers"].items()}
    return {keyf(a["id"]): a["answer"] for a in data.get("parsed", [])}


def observed(it):
    m = it["m"]
    pos = sorted({d["x"] % m for d in it["samples"] if d["label"] == 1})
    neg = sorted({d["x"] % m for d in it["samples"] if d["label"] == 0})
    return pos, neg


def gaps(pos):
    return [pos[i + 1] - pos[i] for i in range(len(pos) - 1)]


def b_mdl(it):
    pos, _ = observed(it)
    return sorted(pos)


def b_obs_gap(it):
    pos, _ = observed(it)
    m = it["m"]
    if len(pos) < 2:
        return sorted(pos)
    g = min(gaps(pos))
    return sorted(set(pos) | {(pos[-1] + g) % m})


def b_class(it):
    pos, _ = observed(it)
    m = it["m"]
    if len(pos) < 2:
        return sorted(pos)  # declared fallback
    g = min(gaps(pos))
    return sorted({r for r in range(m) if (r - pos[0]) % g == 0})


def b_union(it):
    m = it["m"]
    _, neg = observed(it)
    return sorted(set(range(m)) - set(neg))


BASE = {"B_mdl": b_mdl, "B_obs_plus_gap": b_obs_gap, "B_class": b_class, "B_union": b_union}

rows = []
for tag, items_f, arm_f, keyf, default_m in EXPTS:
    items = load_items(items_f, default_m)
    ans = load_answers(arm_f, keyf)
    for pid, a in ans.items():
        if pid not in items:
            print(f"  [{tag}] answer for {pid} has no matching item — skipped")
            continue
        it = items[pid]
        stated = sorted({int(v) for v in a if 0 <= int(v) <= it["m"] - 1})
        rec = {"expt": tag, "id": pid, "stated": stated}
        for name, fn in BASE.items():
            rec[name] = sorted(fn(it)) == stated
        rows.append(rec)

n = len(rows)
print(f"items compared: {n}")
by = {}
for r in rows:
    by.setdefault(r["expt"], []).append(r)

print(f"\n{'expt':6s} {'n':>3s}  " + "  ".join(f"{b:>13s}" for b in BASE))
for tag in [e[0] for e in EXPTS]:
    sub = by.get(tag, [])
    if not sub:
        continue
    print(f"{tag:6s} {len(sub):>3d}  " + "  ".join(
        f"{sum(1 for r in sub if r[b]):>6d}/{len(sub):<6d}" for b in BASE))

print(f"\n{'ALL':6s} {n:>3d}  " + "  ".join(
    f"{sum(1 for r in rows if r[b]):>6d}/{n:<6d}" for b in BASE))

checks = {}
checks["compared all 45 items"] = n == 45
checks["P320-1a: P318 B_class 4/4"] = all(r["B_class"] for r in by.get("P318", [])) and len(by.get("P318", [])) == 4
# the registered sub-criterion said B_obs_plus_gap would be 0/4; it is 1/4 because in
# C2 the observed positives plus one step coincide with the full class. Assert the
# fact, not the criterion — same lesson as P314's recompute.
n_og_p318 = sum(1 for r in by.get("P318", []) if r["B_obs_plus_gap"])
checks["P320-1b: P318 B_obs_plus_gap is 1/4 (registered said 0/4)"] = n_og_p318 == 1
checks["P320-2: P319 B_class 3/3"] = all(r["B_class"] for r in by.get("P319", [])) and len(by.get("P319", [])) == 3
rate = sum(1 for r in rows if r["B_class"]) / n
checks["P320-3 FAILS as registered (B_class < 0.85)"] = rate < 0.85
others = {b: sum(1 for r in rows if r[b]) / n for b in BASE if b != "B_class"}
checks["P320-4: no other baseline reaches 0.85"] = all(v < 0.85 for v in others.values())

print(f"\nB_class overall rate: {rate:.3f}")
print("other rates:", {k: round(v, 3) for k, v in others.items()})
print()
for k, v in checks.items():
    print(f"  [{'PASS' if v else 'FAIL'}] {k}")

mismatches = [r for r in rows if not r["B_class"]]
if mismatches:
    print(f"\nB_class mismatches ({len(mismatches)}):")
    for r in mismatches:
        print(f"  {r['id']:9s} stated={r['stated']}")

json.dump({"n": n, "rows": rows, "checks": checks, "b_class_rate": rate,
           "other_rates": others},
          open(os.path.join(ROOT, "p320_baseline_compare.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)

bad = [k for k, v in checks.items() if not v]
sys.exit(1 if bad else 0)
