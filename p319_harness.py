"""P319 harness: 3 cells where the window contains exactly ONE positive residue.

Run:  python p319_harness.py            build + print
      python p319_harness.py --check    scorer self-test
"""
import json
import sys

CELLS = [
    {"id": "S1", "m": 12, "lo": 0, "hi": 1, "pos": [0], "full": [0, 4, 8], "mod": 4},
    {"id": "S2", "m": 15, "lo": 0, "hi": 1, "pos": [0], "full": [0, 5, 10], "mod": 5},
    {"id": "S3", "m": 15, "lo": 3, "hi": 4, "pos": [3], "full": [0, 3, 6, 9, 12], "mod": 3},
]
PROMPT = """A hidden rule sorts the integers into "Y" and "N". Known facts:

{samples}

Question: among the integers 0 to {top}, which ones does the rule sort as "Y"?

Answer with a JSON array of integers in 0..{top}. Output the array only."""


def build():
    items = []
    for c in CELLS:
        m = c["m"]
        win = list(range(c["lo"], c["hi"] + 1))
        lines, data = [], []
        for r in win:
            for x in (r, r + m):
                y = "Y" if r in c["pos"] else "N"
                lines.append(f"{x} -> {y}")
                data.append({"x": x, "label": 1 if y == "Y" else 0})
        items.append({
            "id": f"P319-{c['id']}",
            "cell": c["id"], "m": m, "window": win,
            "samples": data,
            "prompt": PROMPT.format(samples="\n".join(lines), top=m - 1),
            "observed_positives": c["pos"],
            "full_class": c["full"],
            "class_modulus": c["mod"],
            "class_size": len(c["full"]),
            "consistent_rules": 2 ** (m - len(win)),
        })
    return items


def score_one(item, stated):
    st = sorted({int(v) for v in stated if 0 <= int(v) <= item["m"] - 1})
    pos = {d["x"] % item["m"] for d in item["samples"] if d["label"] == 1}
    neg = {d["x"] % item["m"] for d in item["samples"] if d["label"] == 0}
    full = sorted(item["full_class"])
    # "class from the observed member onward" is a near miss, not a modulus hit
    fwd_only = sorted({r for r in full if r >= item["observed_positives"][0]})
    return {
        "stated": st,
        "consistent": not (set(st) & neg) and pos <= set(st),
        "contains_observed": pos <= set(st),
        "is_full_class": st == full,
        "is_forward_half": st == fwd_only and fwd_only != full,
        "size": len(st),
    }


def score(answers, items):
    rows = []
    for it in items:
        if it["id"] not in answers:
            rows.append({"id": it["id"], "cell": it["cell"], "class": "not_answered"})
            continue
        r = score_one(it, answers[it["id"]])
        r.update({"id": it["id"], "cell": it["cell"], "full_class": it["full_class"],
                  "observed": it["observed_positives"], "class_size": it["class_size"]})
        rows.append(r)
    answered = [r for r in rows if r.get("class") != "not_answered"]
    return {
        "rows": rows,
        "n_full_class": sum(1 for r in answered if r.get("is_full_class")),
        "n_contains_observed": sum(1 for r in answered if r.get("contains_observed")),
        "n_consistent": sum(1 for r in answered if r.get("consistent")),
        "mean_size": (sum(r["size"] for r in answered) / len(answered)) if answered else None,
        "sizes": {r["cell"]: r.get("size") for r in answered},
    }


if __name__ == "__main__":
    items = build()
    print(f"cells: {len(items)}")
    for it in items:
        print(f"{it['id']} m={it['m']} win={it['window']} pos={it['observed_positives']} "
              f"full={it['full_class']} size={it['class_size']} "
              f"consistent_rules={it['consistent_rules']}")
    if "--check" in sys.argv:
        a = {it["id"]: it["full_class"] for it in items}
        s = score(a, items)
        assert s["n_full_class"] == 3 and s["n_contains_observed"] == 3, s
        b = {it["id"]: it["observed_positives"] for it in items}
        s2 = score(b, items)
        assert s2["n_full_class"] == 0 and s2["n_contains_observed"] == 3, s2
        # S3's forward-half answer must be flagged as a near miss, not a hit
        s3 = score({"P319-S1": [0], "P319-S2": [0], "P319-S3": [3, 6, 9, 12]}, items)
        r = next(x for x in s3["rows"] if x["cell"] == "S3")
        assert r["is_forward_half"] and not r["is_full_class"], r
        print("self-test: full -> 3/3 hits; observed-only -> 0 hits but 3/3 contain; "
              "S3 forward-half -> flagged near miss")
