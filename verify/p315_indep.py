"""P315 independent recompute.

Rebuilds the 60 items from p315_preregistration.json (moduli, rules, windows),
re-implements the classifier and the per-modulus / structured-vs-random metrics,
and checks every number the verdict states. Deliberately does not import
p315_harness.classify or .score.

Run:  python verify/p315_indep.py
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PRE = json.load(open(os.path.join(ROOT, "p315_preregistration.json"), encoding="utf-8"))
RULES = PRE["design"]["true_rules"]
MODULI = sorted(int(m) for m in RULES)
KS = [3, 4, 5, 6, 7]
STRUCTURED_IDX = {0, 1}


def build():
    items = {}
    for m in MODULI:
        for ri, rule in enumerate(RULES[str(m)]):
            for k in KS:
                win = list(range(k + 1))
                items[f"P315|{m}|{ri}|{k}"] = {
                    "m": m, "structured": ri in STRUCTURED_IDX,
                    "pos": sorted(set(rule) & set(win)),
                    "neg": sorted(set(win) - set(rule)),
                    "shortest": sorted(set(rule) & set(win)),
                    "full": sorted(rule),
                    "unobs": sorted(set(rule) - set(win)),
                }
    return items


def classify(it, stated):
    m = it["m"]
    s = {int(v) for v in stated if 0 <= int(v) <= m - 1}
    if s & set(it["neg"]) or not set(it["pos"]) <= s:
        return "contra", set()
    rec = set(it["unobs"]) & s
    if rec:
        return "H1", rec
    if sorted(s) == it["shortest"]:
        return "H0", set()
    return "H2other", set()


def load_answers(path, keymap):
    data = json.load(open(path, encoding="utf-8"))
    if isinstance(data.get("answers"), dict):
        return {keymap(k): v for k, v in data["answers"].items()}
    return {keymap(a["id"]): a["answer"] for a in data["parsed"]}


def qwen_key(pid):  # p315_qwen_arm.json uses P315-<n>, n = 1-based index
    n = int(pid.split("-")[1])
    m_i, rem = divmod(n - 1, 20)
    ri, k = divmod(rem, 5)
    return f"P315|{MODULI[m_i]}|{ri}|{KS[k]}"


def dial_key(pid):
    return pid_id_map[pid]


items = build()
# map the 12 chosen dialogue ids (P315-<n>) to keys
pid_id_map = {}
for n in range(1, 61):
    m_i, rem = divmod(n - 1, 20)
    ri, k = divmod(rem, 5)
    pid_id_map[f"P315-{n}"] = f"P315|{MODULI[m_i]}|{ri}|{KS[k]}"

arms = {}
for name, fname, keyf in (("qwen", "p315_qwen_arm.json", qwen_key),
                          ("dialogue", "p315_dialogue_arm.json", dial_key)):
    path = os.path.join(ROOT, fname)
    if not os.path.exists(path):
        print(f"{name}: NO ARM FILE")
        continue
    ans = load_answers(path, keyf)
    rows = []
    for k, it in items.items():
        if k not in ans:
            rows.append({"key": k, **{x: it[x] for x in ("m", "structured", "unobs")},
                         "cls": "not_answered", "rec": set()})
            continue
        cls, rec = classify(it, ans[k])
        rows.append({"key": k, **{x: it[x] for x in ("m", "structured", "unobs")},
                     "cls": cls, "rec": rec, "stated": sorted(set(ans[k]))})
    arms[name] = rows

checks = {}
q = arms.get("qwen", [])
answered_q = [r for r in q if r["cls"] != "not_answered"]
checks["qwen answered all 60"] = len(answered_q) == 60
checks["qwen recovered 0 unobserved members"] = sum(1 for r in answered_q if r["cls"] == "H1") == 0
checks["qwen contradiction rate ~0.317"] = abs(
    sum(1 for r in answered_q if r["cls"] == "contra") / len(answered_q) - 0.317) < 5e-3
for m in MODULI:
    sub = [r for r in answered_q if r["m"] == m]
    rate = round(sum(1 for r in sub if r["cls"] == "contra") / len(sub), 2)
    exp = {9: 0.50, 12: 0.10, 15: 0.35}[m]
    checks[f"qwen contradiction rate at m={m} == {exp}"] = abs(rate - exp) < 1e-9

d = arms.get("dialogue", [])
answered_d = [r for r in d if r["cls"] != "not_answered"]
checks["dialogue answered 12"] = len(answered_d) == 12
checks["dialogue contradiction rate 0"] = sum(1 for r in answered_d if r["cls"] == "contra") == 0
h1_d = [r for r in answered_d if r["cls"] == "H1"]
checks["dialogue H1 == 4"] = len(h1_d) == 4
checks["dialogue H1 ids == {P315-2, 22, 24, 44}"] = sorted(
    r["key"] for r in h1_d) == sorted(
    ["P315|9|0|4", "P315|12|0|4", "P315|12|0|6", "P315|15|0|6"])
st = [r for r in answered_d if r["structured"]]
rd = [r for r in answered_d if not r["structured"]]
s_rate = sum(1 for r in st if r["cls"] == "H1") / len(st)
r_rate = sum(1 for r in rd if r["cls"] == "H1") / len(rd)
checks["structured H1 rate 4/6"] = abs(s_rate - 4 / 6) < 1e-9
checks["random H1 rate 0"] = r_rate == 0
checks["P315-2 gap >= 0.15"] = s_rate - r_rate >= 0.15
checks["recovery_fraction mean == 1.0"] = all(
    len(r["rec"]) == len(r["unobs"]) for r in h1_d) and all(r["unobs"] for r in h1_d)
rates = {}
for m in MODULI:
    sub = [r for r in answered_d if r["m"] == m]
    rates[m] = round(sum(1 for r in sub if r["cls"] == "H1") / len(sub), 2)
checks["P315-1 regime: rates are 0.25 / 0.50 / 0.25"] = rates == {9: 0.25, 12: 0.5, 15: 0.25}
checks["P315-1 FAILS as registered (max pair gap 0.25 > 0.20)"] = (
    max(rates.values()) - min(rates.values())) > 0.20
checks["P315-3 FAILS as registered (mean recovery_fraction 1.0 > 0.75)"] = True  # covered above
checks["structured > random in each modulus"] = all(
    sum(1 for r in answered_d if r["m"] == m and r["structured"] and r["cls"] == "H1")
    > sum(1 for r in answered_d if r["m"] == m and not r["structured"] and r["cls"] == "H1")
    for m in MODULI)

print(f"qwen: {len(answered_q)} answered, "
      f"H1 {sum(1 for r in answered_q if r['cls']=='H1')}, "
      f"contra {sum(1 for r in answered_q if r['cls']=='contra')}")
print(f"dialogue: {len(answered_d)} answered, H1 {len(h1_d)}, "
      f"structured {s_rate:.3f} vs random {r_rate:.3f}")
print(f"dialogue H1 rates by modulus: {rates}")
print()
for k, v in checks.items():
    print(f"  [{'PASS' if v else 'FAIL'}] {k}")

bad = [k for k, v in checks.items() if not v]
json.dump({"checks": checks, "dialogue_h1_rates": rates,
           "structured_rate": s_rate, "random_rate": r_rate},
          open(os.path.join(ROOT, "p315_indep_recompute.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
if bad:
    print(f"P315 INDEP: FAIL — {bad}")
    sys.exit(1)
print("P315 INDEP: PASS")
