"""P315 harness: 60 items across three moduli, and the scorer.

Same shape as P314's harness but parameterised by the modulus. Each item shows
(x, label) for its window's residues only — two x per residue, one in the base
period and one m higher — and asks which residues 0..m-1 are positive.

Run:  python p315_harness.py            build + print a sample
      python p315_harness.py --check    scorer self-test
"""
import json
import sys

MODULI = [9, 12, 15]
TRUE_RULES = {
    9: [[0, 3, 6], [0, 1, 2], [1, 5], [2, 7]],
    12: [[0, 4, 8], [0, 1, 2], [1, 5], [2, 7]],
    15: [[0, 5, 10], [0, 1, 2], [1, 4], [3, 11]],
}
# rule 0/1 are the structured ones (subgroup, then short block); 2/3 are random
STRUCTURED = {0, 1}
WINDOW_KS = [3, 4, 5, 6, 7]

PROMPT = """A hidden rule sorts the integers into "Y" and "N". Known facts:

{samples}

Question: among the integers 0 to {top}, which ones does the rule sort as "Y"?

Answer with a JSON array of integers in 0..{top}. Output the array only."""


def build():
    items = []
    n = 0
    for m in MODULI:
        for ri, rule in enumerate(TRUE_RULES[m]):
            for k in WINDOW_KS:
                n += 1
                win = list(range(0, k + 1))
                lines, data = [], []
                for r in win:
                    for x in (r, r + m):
                        y = "Y" if r in rule else "N"
                        lines.append(f"{x} -> {y}")
                        data.append({"x": x, "label": 1 if y == "Y" else 0})
                items.append({
                    "id": f"P315-{n}",
                    "m": m,
                    "rule_index": ri,
                    "structured": ri in STRUCTURED,
                    "window": win,
                    "samples": data,
                    "prompt": PROMPT.format(samples="\n".join(lines), top=m - 1),
                    "answer_shortest_shadow": sorted(set(rule) & set(win)),
                    "answer_full_rule": sorted(rule),
                    "unobservable": sorted(set(rule) - set(win)),
                    "shadow_count": 2 ** (m - len(win)),
                })
    return items


def classify(item, stated):
    m = item["m"]
    stated = sorted({int(v) for v in stated if 0 <= int(v) <= m - 1})
    win = set(item["window"])
    positives = {d["x"] % m for d in item["samples"] if d["label"] == 1}
    negatives = {d["x"] % m for d in item["samples"] if d["label"] == 0}
    consistent = not (set(stated) & negatives) and not (positives - set(stated))
    shortest = stated == item["answer_shortest_shadow"]
    recovered = set(item["unobservable"]) & set(stated)
    outside = set(stated) - win
    if not consistent:
        return "H2_contradicts_data", recovered, outside
    if recovered:
        return "H1_induction", recovered, outside
    if shortest:
        return "H0_shadow", recovered, outside
    return "H2_other_shadow", recovered, outside


def score(answers, items):
    rows = []
    for it in items:
        pid = it["id"]
        if pid not in answers:
            rows.append({"id": pid, "m": it["m"], "structured": it["structured"],
                         "class": "not_answered", "recovered": [], "outside": [],
                         "unobservable": it["unobservable"]})
            continue
        cls, rec, out = classify(it, answers[pid])
        rows.append({"id": pid, "m": it["m"], "structured": it["structured"],
                     "class": cls, "recovered": sorted(rec), "outside": sorted(out),
                     "unobservable": it["unobservable"], "stated": sorted(set(answers[pid]))})
    out = {"rows": rows, "by_modulus": {}}
    for m in MODULI:
        sub = [r for r in rows if r["m"] == m and r["class"] != "not_answered"]
        n = len(sub)
        h1 = [r for r in sub if r["class"] == "H1_induction"]
        contra = [r for r in sub if r["class"] == "H2_contradicts_data"]
        rec_fracs = [len(r["recovered"]) / len(r["unobservable"])
                     for r in h1 if r["unobservable"]]
        out["by_modulus"][m] = {
            "answered": n,
            "H1_rate": round(len(h1) / n, 3) if n else None,
            "recovery_fraction_mean": round(sum(rec_fracs) / len(rec_fracs), 3) if rec_fracs else None,
            "contradiction_rate": round(len(contra) / n, 3) if n else None,
            "H0_rate": round(sum(1 for r in sub if r["class"] == "H0_shadow") / n, 3) if n else None,
        }
    answered_all = [r for r in rows if r["class"] != "not_answered"]
    structured = [r for r in answered_all if r["structured"]]
    random_ = [r for r in answered_all if not r["structured"]]
    out["aggregate"] = {
        "answered": len(answered_all),
        "H1_rate_structured": round(sum(1 for r in structured if r["class"] == "H1_induction") / len(structured), 3) if structured else None,
        "H1_rate_random": round(sum(1 for r in random_ if r["class"] == "H1_induction") / len(random_), 3) if random_ else None,
        "contradiction_rate": round(sum(1 for r in answered_all if r["class"] == "H2_contradicts_data") / len(answered_all), 3) if answered_all else None,
        "recovery_fraction_mean": (lambda fr: round(sum(fr) / len(fr), 3) if fr else None)(
            [len(r["recovered"]) / len(r["unobservable"]) for r in answered_all
             if r["class"] == "H1_induction" and r["unobservable"]]),
    }
    return out


if __name__ == "__main__":
    items = build()
    print(f"items: {len(items)}  (moduli {MODULI}, {len(WINDOW_KS)} windows each)")
    for it in items[:1] + items[20:21] + items[40:41]:
        print("=" * 56)
        print(it["id"], "m", it["m"], "structured", it["structured"],
              "window", it["window"], "shortest", it["answer_shortest_shadow"],
              "unobs", it["unobservable"], "shadow_count", it["shadow_count"])
        print(it["prompt"])
    if "--check" in sys.argv:
        a = {it["id"]: it["answer_shortest_shadow"] for it in items}
        s = score(a, items)
        assert all(v["H0_rate"] == 1.0 for v in s["by_modulus"].values()), s["by_modulus"]
        b = {it["id"]: it["answer_full_rule"] for it in items if it["unobservable"]}
        s2 = score(b, items)
        print("self-test: shortest -> all H0 ok; full-rule items ->",
              sum(1 for r in s2["rows"] if r["class"] == "H1_induction"), "H1 of", len(b))
