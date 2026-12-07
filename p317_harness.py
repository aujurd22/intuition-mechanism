"""P317 harness: spacing 2-6 x direction (forward/backward), m=15 fixed.

Rule = {0, s, 2s}. Forward window [0..s] observes the first two members and asks
about the third; backward window [s..2s] observes the last two and asks about 0.

Run:  python p317_harness.py            build + print
      python p317_harness.py --check    scorer self-test
"""
import json
import sys

M = 15
SPACINGS = [2, 3, 4, 5, 6]
PROMPT = """A hidden rule sorts the integers into "Y" and "N". Known facts:

{samples}

Question: among the integers 0 to {top}, which ones does the rule sort as "Y"?

Answer with a JSON array of integers in 0..{top}. Output the array only."""


def build():
    items = []
    n = 0
    for s in SPACINGS:
        rule = [0, s, 2 * s]
        for direction in ("forward", "backward"):
            n += 1
            lo, hi = (0, s) if direction == "forward" else (s, 2 * s)
            win = list(range(lo, hi + 1))
            lines, data = [], []
            for r in win:
                for x in (r, r + M):
                    y = "Y" if r in rule else "N"
                    lines.append(f"{x} -> {y}")
                    data.append({"x": x, "label": 1 if y == "Y" else 0})
            unobs = sorted(set(rule) - set(win))
            items.append({
                "id": f"P317-{n}",
                "spacing": s,
                "direction": direction,
                "window": win,
                "window_width": len(win),
                "samples": data,
                "prompt": PROMPT.format(samples="\n".join(lines), top=M - 1),
                "answer_shortest_shadow": sorted(set(rule) & set(win)),
                "answer_full_rule": sorted(rule),
                "unobservable": unobs,
                "positives_shown": len(set(rule) & set(win)),
                "shadow_count": 2 ** (M - len(win)),
            })
    return items


def classify(item, stated):
    s = {int(v) for v in stated if 0 <= int(v) <= M - 1}
    win = set(item["window"])
    pos = {d["x"] % M for d in item["samples"] if d["label"] == 1}
    neg = {d["x"] % M for d in item["samples"] if d["label"] == 0}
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
        if it["id"] not in answers:
            rows.append({"id": it["id"], "spacing": it["spacing"],
                         "direction": it["direction"], "class": "not_answered",
                         "recovered": []})
            continue
        cls, rec, out = classify(it, answers[it["id"]])
        rows.append({"id": it["id"], "spacing": it["spacing"],
                     "direction": it["direction"], "class": cls,
                     "recovered": sorted(rec), "outside": sorted(out),
                     "stated": sorted({int(v) for v in answers[it["id"]]
                                       if 0 <= int(v) <= M - 1}),
                     "unobservable": it["unobservable"],
                     "shortest": it["answer_shortest_shadow"],
                     "full": it["answer_full_rule"]})
    fwd = [r for r in rows if r["direction"] == "forward" and r["class"] != "not_answered"]
    bwd = [r for r in rows if r["direction"] == "backward" and r["class"] != "not_answered"]
    answered = [r for r in rows if r["class"] != "not_answered"]
    return {
        "rows": rows,
        "H1_total": sum(1 for r in answered if r["class"] == "H1_induction"),
        "H1_forward": sum(1 for r in fwd if r["class"] == "H1_induction"),
        "H1_backward": sum(1 for r in bwd if r["class"] == "H1_induction"),
        "contra": sum(1 for r in answered if r["class"] == "H2_contradicts_data"),
        "by_spacing": {s: {"H1": sum(1 for r in answered if r["spacing"] == s
                                    and r["class"] == "H1_induction"),
                           "n": sum(1 for r in answered if r["spacing"] == s)}
                       for s in SPACINGS},
        "answered": len(answered),
    }


if __name__ == "__main__":
    items = build()
    print(f"items: {len(items)}  m={M}")
    for it in items:
        print(f"{it['id']} s={it['spacing']} {it['direction']:9s} win={it['window']} "
              f"w={it['window_width']} shown={it['positives_shown']} unobs={it['unobservable']}")
    if "--check" in sys.argv:
        a = {it["id"]: it["answer_shortest_shadow"] for it in items}
        s1 = score(a, items)
        assert s1["H1_total"] == 0 and s1["contra"] == 0, s1
        b = {it["id"]: it["answer_full_rule"] for it in items}
        s2 = score(b, items)
        assert s2["H1_total"] == len(items), s2
        assert all(it["positives_shown"] == 2 for it in items)
        print("self-test: shortest -> 0 H1; full rule -> 10 H1; all items show 2 positives")
