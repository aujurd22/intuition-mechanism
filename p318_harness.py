"""P318 harness: 4 cells, each with one observation set and TWO scoring standards
that are indistinguishable on the data shown (a full residue class vs a
truncation of it).

Run:  python p318_harness.py            build + print
      python p318_harness.py --check    scorer self-test
"""
import json
import sys

CELLS = [
    {"id": "C1", "m": 12, "s": 3, "lo": 0, "hi": 3,
     "full": [0, 3, 6, 9], "trunc": [0, 3, 6]},
    {"id": "C2", "m": 12, "s": 3, "lo": 0, "hi": 6,
     "full": [0, 3, 6, 9], "trunc": [0, 3, 6]},
    {"id": "C3", "m": 15, "s": 3, "lo": 0, "hi": 3,
     "full": [0, 3, 6, 9, 12], "trunc": [0, 3, 6]},
    {"id": "C4", "m": 15, "s": 3, "lo": 0, "hi": 6,
     "full": [0, 3, 6, 9, 12], "trunc": [0, 3, 6]},
]
PROMPT = """A hidden rule sorts the integers into "Y" and "N". Known facts:

{samples}

Question: among the integers 0 to {top}, which ones does the rule sort as "Y"?

Answer with a JSON array of integers in 0..{top}. Output the array only."""


def build():
    items = []
    for c in CELLS:
        m, s = c["m"], c["s"]
        win = list(range(c["lo"], c["hi"] + 1))
        # the observed positives are the true-rule members inside the window; the
        # window always sits inside the class members 0, s, 2s (they agree)
        positives = [r for r in win if r % s == 0 and r < 3 * s]
        lines, data = [], []
        for r in win:
            for x in (r, r + m):
                y = "Y" if r in positives else "N"
                lines.append(f"{x} -> {y}")
                data.append({"x": x, "label": 1 if y == "Y" else 0})
        items.append({
            "id": f"P318-{c['id']}",
            "cell": c["id"], "m": m, "s": s, "window": win,
            "samples": data,
            "prompt": PROMPT.format(samples="\n".join(lines), top=m - 1),
            "full_class": c["full"], "truncation": c["trunc"],
            "observed_positives": positives,
            "class_size": m // s,
            "unseen_in_class": [r for r in c["full"] if r not in win],
            "shadow_count": 2 ** (m - len(win)),
        })
    return items


def score_one(item, stated):
    st = sorted({int(v) for v in stated if 0 <= int(v) <= item["m"] - 1})
    pos = {d["x"] % item["m"] for d in item["samples"] if d["label"] == 1}
    neg = {d["x"] % item["m"] for d in item["samples"] if d["label"] == 0}
    consistent = not (set(st) & neg) and pos <= set(st)
    return {
        "stated": st,
        "consistent": consistent,
        "is_full_class": st == sorted(item["full_class"]),
        "contains_truncation": set(item["truncation"]) <= set(st),
        "is_truncation": st == sorted(item["truncation"]),
        "overshoot_members": sorted(set(st) - set(item["truncation"])),
        "size": len(st),
    }


def score(answers, items):
    rows = []
    for it in items:
        if it["id"] not in answers:
            rows.append({"id": it["id"], "cell": it["cell"], "class": "not_answered"})
            continue
        r = score_one(it, answers[it["id"]])
        r["id"] = it["id"]
        r["cell"] = it["cell"]
        r["class_size"] = it["class_size"]
        r["full_class"] = it["full_class"]
        r["truncation"] = it["truncation"]
        rows.append(r)
    return {
        "rows": rows,
        "n_full_class": sum(1 for r in rows if r.get("is_full_class")),
        "n_contains_truncation": sum(1 for r in rows if r.get("contains_truncation")),
        "n_consistent": sum(1 for r in rows if r.get("consistent")),
        "sizes": {r["cell"]: r.get("size") for r in rows},
    }


if __name__ == "__main__":
    items = build()
    print(f"cells: {len(items)}")
    for it in items:
        print(f"{it['id']} m={it['m']} s={it['s']} win={it['window']} "
              f"seen={it['observed_positives']} class_size={it['class_size']} "
              f"full={it['full_class']} trunc={it['truncation']} "
              f"unseen_in_class={it['unseen_in_class']}")
        print("  prompt:", it["prompt"].split("Known facts:")[1].strip()[:120].replace("\n", " | "))
    if "--check" in sys.argv:
        a = {it["id"]: it["full_class"] for it in items}
        s1 = score(a, items)
        assert s1["n_full_class"] == 4 and s1["n_contains_truncation"] == 4, s1
        b = {it["id"]: it["truncation"] for it in items}
        s2 = score(b, items)
        assert s2["n_full_class"] == 0 and s2["n_contains_truncation"] == 4, s2
        assert all(it["shadow_count"] >= 2 ** (it["m"] - len(it["window"])) for it in items)
        print("self-test: full class -> 4/4 full, 4/4 contains truncation; "
              "truncation -> 0/4 full, 4/4 contains truncation")
