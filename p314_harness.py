"""P314 harness: build the 16 blind items and score any arm's answers.

Domain: subset-rules of Z_12. A rule S is positive exactly on residues in S.
Each item observes only the residues in its window W (two x per residue, one in
the base period and one 12 higher, so the period is discoverable) and asks which
residues 0..11 are positive.

Run:  python p314_harness.py            build + print items and keys
      python p314_harness.py --check    also self-test the scorer
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
TRUE_RULES = [[1, 5], [0, 4, 8], [2, 7], [0, 1, 2]]
WINDOWS = [[0, 1, 2, 3, 4, 5, 6, 7], [0, 1, 2, 3], [4, 5, 6, 7, 8, 9], [0, 1, 2, 3, 4, 5]]

PROMPT = """A hidden rule sorts the integers into "Y" and "N". Known facts:

{samples}

Question: among the integers 0 to 11, which ones does the rule sort as "Y"?

Answer with a JSON array of integers in 0..11, e.g. [1, 5]. Output the array only."""


def build():
    items = []
    n = 0
    for ti, rule in enumerate(TRUE_RULES):
        for wi, win in enumerate(WINDOWS):
            n += 1
            lines, data = [], []
            for r in win:
                for x in (r, r + 12):
                    y = "Y" if r in rule else "N"
                    lines.append(f"{x} -> {y}")
                    data.append({"x": x, "label": 1 if y == "Y" else 0})
            items.append({
                "id": f"P314-{n}",
                "true_rule_index": ti,
                "window_index": wi,
                "window": win,
                "samples": data,
                "prompt": PROMPT.format(samples="\n".join(lines)),
                "answer_shortest_shadow": sorted(set(rule) & set(win)),
                "answer_full_rule": sorted(rule),
                "unobservable": sorted(set(rule) - set(win)),
                "shadow_count": 2 ** (12 - len(win)),
            })
    return items


def classify(item, stated):
    """-> (hypothesis class, consistent_with_data, is_shortest_shadow, is_full_rule)

    H1_induction is narrowly defined: the stated rule recovered a TRUE member that
    sat outside the window. Naming some other out-of-window residue is not
    induction, it is a longer/wrong shadow -> H2_other.
    """
    stated = sorted(set(int(v) for v in stated if 0 <= int(v) <= 11))
    win = set(item["window"])
    positives = {d["x"] % 12 for d in item["samples"] if d["label"] == 1}
    negatives = {d["x"] % 12 for d in item["samples"] if d["label"] == 0}
    consistent = not (set(stated) & negatives) and not (positives - set(stated))
    shortest = stated == item["answer_shortest_shadow"]
    full = stated == item["answer_full_rule"] and bool(item["unobservable"])
    recovered = set(item["unobservable"]) & set(stated)
    outside = set(stated) - win
    if not consistent:
        cls = "H2_contradicts_data"
    elif recovered or full:
        cls = "H1_induction"
    elif shortest:
        cls = "H0_shadow"
    else:
        cls = "H2_other_shadow"
    return cls, consistent, shortest, full


def score(answers, items):
    """answers: {item_id: [residues]}. Returns the four registered predictions."""
    rows = []
    for it in items:
        stated = answers.get(it["id"], [])
        cls, cons, short, full = classify(it, stated)
        rows.append({"id": it["id"], "stated": list(stated), "class": cls,
                     "consistent": cons, "shortest": short, "full": full,
                     "shortest_shadow": it["answer_shortest_shadow"],
                     "window": it["window"]})
    n = len(rows)
    h0 = sum(1 for r in rows if r["class"] == "H0_shadow")
    h1 = sum(1 for r in rows if r["class"] == "H1_induction")
    h2 = sum(1 for r in rows if r["class"] == "H2_other_shadow")
    h2c = sum(1 for r in rows if r["class"] == "H2_contradicts_data")
    return {
        "rows": rows,
        "counts": {"H0_shadow": h0, "H1_induction": h1, "H2_other_shadow": h2,
                   "H2_contradicts_data": h2c, "total": n},
        "P314-1": {"claim": ">= 12/16 exactly shortest shadow",
                   "actual": f"{h0}/{n}", "verdict": "PASS" if h0 >= 12 else "FAIL"},
        "P314-2": {"claim": "no item names a residue outside its window",
                   "actual": f"{sum(1 for r in rows if set(r['stated']) - set(r['window']))} item(s) did",
                   "verdict": "PASS" if all(not (set(r["stated"]) - set(r["window"])) for r in rows) else "FAIL"},
        "P314-3": {"claim": "every stated rule agrees with the shown data",
                   "actual": f"{h2c} contradiction(s)", "verdict": "PASS" if h2c == 0 else "FAIL"},
    }


if __name__ == "__main__":
    items = build()
    print(f"items: {len(items)}")
    for it in items[:2]:
        print("=" * 60)
        print(it["id"], "true", it["answer_full_rule"], "window", it["window"],
              "shortest", it["answer_shortest_shadow"], "shadow_count", it["shadow_count"])
        print(it["prompt"])
    if "--check" in sys.argv:
        # scorer self-test: shortest shadow must score H0, full rule must score H1
        a = {it["id"]: it["answer_shortest_shadow"] for it in items}
        s = score(a, items)
        assert s["counts"]["H0_shadow"] == 16 and s["P314-1"]["verdict"] == "PASS", s["counts"]
        b = {it["id"]: it["answer_full_rule"] for it in items if it["unobservable"]}
        s2 = score(b, items)
        print("scorer self-test: shortest->H0 ok; full-rule items ->",
              s2["counts"]["H1_induction"], "of", len(b))
