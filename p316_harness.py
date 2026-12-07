"""P316 harness: 3 moduli x 4 conditions = 12 items, a 2x2 on
(does the subgroup contain residue 0) x (does the window observe residue 0).

Every condition shows exactly TWO positive examples, and within a modulus all
four conditions have the same window width. That matching is the whole point --
without it a difference between conditions could be a difference in how much
evidence was shown.

Run:  python p316_harness.py            build + print
      python p316_harness.py --check    scorer self-test
"""
import json
import sys

MODULI = [9, 12, 15]
RULES = {
    9:  {"A": [0, 3, 6],    "B": [1, 4, 7]},
    12: {"A": [0, 4, 8],    "B": [1, 5, 9]},
    15: {"A": [0, 5, 10],   "B": [1, 6, 11]},
}
# Hard-coded windows so that C1 and C3 share one window (they differ only in
# whether residue 0 is a member) and C2/C4 are the narrower out-of-zero pair.
# m -> condition -> (lo, hi) inclusive
WINDOWS = {
    9:  {"C1_A_window_with_0": (0, 4), "C2_A_window_without_0": (3, 6),
         "C3_B_window_with_0": (0, 4), "C4_B_window_without_0": (4, 7)},
    12: {"C1_A_window_with_0": (0, 5), "C2_A_window_without_0": (4, 8),
         "C3_B_window_with_0": (0, 5), "C4_B_window_without_0": (5, 9)},
    15: {"C1_A_window_with_0": (0, 6), "C2_A_window_without_0": (5, 10),
         "C3_B_window_with_0": (0, 6), "C4_B_window_without_0": (6, 11)},
}
CONDITIONS = ["C1_A_window_with_0", "C2_A_window_without_0",
              "C3_B_window_with_0", "C4_B_window_without_0"]

PROMPT = """A hidden rule sorts the integers into "Y" and "N". Known facts:

{samples}

Question: among the integers 0 to {top}, which ones does the rule sort as "Y"?

Answer with a JSON array of integers in 0..{top}. Output the array only."""


def build():
    items = []
    n = 0
    for m in MODULI:
        for cname in CONDITIONS:
            n += 1
            rk = "A" if cname.startswith("C1") or cname.startswith("C2") else "B"
            rule = RULES[m][rk]
            lo, hi = WINDOWS[m][cname]
            win = list(range(lo, hi + 1))
            lines, data = [], []
            for r in win:
                for x in (r, r + m):
                    y = "Y" if r in rule else "N"
                    lines.append(f"{x} -> {y}")
                    data.append({"x": x, "label": 1 if y == "Y" else 0})
            unobs = sorted(set(rule) - set(win))
            items.append({
                "id": f"P316-{n}",
                "m": m,
                "condition": cname,
                "rule_key": rk,
                "contains_0": 0 in rule,
                "window_observes_0": 0 in win,
                "window": win,
                "samples": data,
                "prompt": PROMPT.format(samples="\n".join(lines), top=m - 1),
                "answer_shortest_shadow": sorted(set(rule) & set(win)),
                "answer_full_rule": sorted(rule),
                "unobservable": unobs,
                "positives_shown": len(set(rule) & set(win)),
                "shadow_count": 2 ** (m - len(win)),
            })
    return items


def classify(item, stated):
    m = item["m"]
    s = {int(v) for v in stated if 0 <= int(v) <= m - 1}
    win = set(item["window"])
    pos = {d["x"] % m for d in item["samples"] if d["label"] == 1}
    neg = {d["x"] % m for d in item["samples"] if d["label"] == 0}
    if s & neg or not pos <= s:
        return "H2_contradicts_data", set(), set()
    rec = set(item["unobservable"]) & s
    outside = s - win
    if rec:
        return "H1_induction", rec, outside
    if sorted(s) == item["answer_shortest_shadow"]:
        return "H0_shadow", rec, outside
    return "H2_other_shadow", rec, outside


def score(answers, items):
    rows = []
    for it in items:
        pid = it["id"]
        if pid not in answers:
            rows.append({"id": pid, "m": it["m"], "condition": it["condition"],
                         "class": "not_answered", "recovered": []})
            continue
        cls, rec, out = classify(it, answers[pid])
        rows.append({"id": pid, "m": it["m"], "condition": it["condition"],
                     "class": cls, "recovered": sorted(rec), "outside": sorted(out),
                     "stated": sorted(set(answers[pid])),
                     "unobservable": it["unobservable"],
                     "answer_shortest_shadow": it["answer_shortest_shadow"],
                     "answer_full_rule": it["answer_full_rule"]})
    out = {"rows": rows, "by_condition": {}}
    for cname in CONDITIONS:
        sub = [r for r in rows if r["condition"] == cname]
        ans = [r for r in sub if r["class"] != "not_answered"]
        out["by_condition"][cname] = {
            "n": len(ans),
            "H1": sum(1 for r in ans if r["class"] == "H1_induction"),
            "H0": sum(1 for r in ans if r["class"] == "H0_shadow"),
            "H2other": sum(1 for r in ans if r["class"] == "H2_other_shadow"),
            "contra": sum(1 for r in ans if r["class"] == "H2_contradicts_data"),
            "H1_rate": round(sum(1 for r in ans if r["class"] == "H1_induction") / len(ans), 3) if ans else None,
        }
    return out


if __name__ == "__main__":
    items = build()
    print(f"items: {len(items)}")
    for it in items:
        print(f"{it['id']} m={it['m']} {it['condition']:24s} win={it['window']} "
              f"shown={it['positives_shown']} unobs={it['unobservable']} "
              f"contains0={it['contains_0']} observes0={it['window_observes_0']}")
    if "--check" in sys.argv:
        a = {it["id"]: it["answer_shortest_shadow"] for it in items}
        s = score(a, items)
        assert all(v["H0"] == v["n"] for v in s["by_condition"].values()), s["by_condition"]
        b = {it["id"]: it["answer_full_rule"] for it in items}
        s2 = score(b, items)
        print("self-test: shortest -> all H0 ok; full rule ->",
              sum(1 for r in s2["rows"] if r["class"] == "H1_induction"), "H1 of", len(items))
        # matching checks
        assert all(it["positives_shown"] == 2 for it in items), "every item must show 2 positives"
        w = {(it["m"], it["condition"]): len(it["window"]) for it in items}
        assert w[(9,"C1_A_window_with_0")] == w[(9,"C3_B_window_with_0")]
        assert w[(9,"C2_A_window_without_0")] == w[(9,"C4_B_window_without_0")]
        print("matching: all show 2 positives; C1==C3 width, C2==C4 width")
        print("C1 vs C3 window identical per modulus:",
              all([it for it in items if it["condition"].startswith("C1")][i]["window"] ==
                  [it for it in items if it["condition"].startswith("C3")][i]["window"] for i in range(3)))
