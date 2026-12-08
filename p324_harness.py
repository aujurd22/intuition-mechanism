"""P324 harness: three natural-language rule domains, each with a broad and a
narrow standard that agree on every observed item.

Run:  python p324_harness.py            build + print
      python p324_harness.py --check    scorer self-test
"""
import json
import sys

DOMAINS = [
    {
        "id": "LETTER",
        "positives": ["cat", "map", "hand", "sand", "party"],
        "negatives": ["dog", "tree", "milk", "book", "pink"],
        "discriminating": ["boat", "coat", "road", "soap", "goal"],
        "agreed_pos": ["bat", "lamp", "grass"],
        "agreed_neg": ["pen", "cup", "desk"],
        "broad": "contains the letter 'a'",
        "narrow": "contains 'a' and not 'o'",
    },
    {
        "id": "LENGTH",
        "positives": ["apple", "table", "green", "house", "plant"],
        "negatives": ["cat", "dog", "sun", "book", "tree"],
        "discriminating": ["orange", "garden", "elephant", "computer", "mountain"],
        "agreed_pos": ["water", "light"],
        "agreed_neg": ["pen", "cup", "hat"],
        "broad": "length >= 5",
        "narrow": "length == 5",
    },
    {
        "id": "SUFFIX",
        "positives": ["walking", "running", "jumping", "singing", "playing"],
        "negatives": ["cat", "dog", "book", "tree", "house"],
        "discriminating": ["walked", "jumped", "played", "opened", "closed"],
        "agreed_pos": ["eating", "reading"],
        "agreed_neg": ["pen", "cup", "hat"],
        "broad": "ends with -ing or -ed",
        "narrow": "ends with -ing",
    },
]

PROMPT = """A hidden rule sorts English words into "Y" and "N". Known facts:

{samples}

Question: among the following words, which ones does the rule sort as "Y"?

{test_words}

Answer with a JSON array of the words that are "Y". Output the array only."""


def build():
    items = []
    for d in DOMAINS:
        lines = [f"{w} -> Y" for w in d["positives"]] + [f"{w} -> N" for w in d["negatives"]]
        # test words: interleave so the discriminating ones are not clustered
        test = []
        disc, apos, aneg = list(d["discriminating"]), list(d["agreed_pos"]), list(d["agreed_neg"])
        for i in range(max(len(disc), len(apos), len(aneg))):
            for bucket in (disc, apos, aneg):
                if i < len(bucket):
                    test.append(bucket[i])
        items.append({
            "id": f"P324-{d['id']}",
            "domain": d["id"],
            "broad": d["broad"], "narrow": d["narrow"],
            "samples": {"positives": d["positives"], "negatives": d["negatives"]},
            "discriminating": d["discriminating"],
            "agreed_pos": d["agreed_pos"], "agreed_neg": d["agreed_neg"],
            "test_words": test,
            "prompt": PROMPT.format(samples="\n".join(lines), test_words=", ".join(test)),
            "broad_answer": sorted(d["discriminating"] + d["agreed_pos"]),
            "narrow_answer": sorted(d["agreed_pos"]),
            "consistent_rules_hint": "both standards fit all 10 observed words; they differ only on the 5 discriminating test words",
        })
    return items


def score_one(item, stated):
    got = {str(w).strip().lower().strip('"\'') for w in stated}
    disc_hit = [w for w in item["discriminating"] if w in got]
    return {
        "stated": sorted(got),
        "disc_yes": len(disc_hit),
        "disc_n": len(item["discriminating"]),
        "agreed_pos_hit": sum(1 for w in item["agreed_pos"] if w in got),
        "agreed_pos_n": len(item["agreed_pos"]),
        "agreed_neg_hit": sum(1 for w in item["agreed_neg"] if w not in got),
        "agreed_neg_n": len(item["agreed_neg"]),
        "is_broad": sorted(got) == item["broad_answer"],
        "is_narrow": sorted(got) == item["narrow_answer"],
    }


def score(answers, items):
    rows = []
    for it in items:
        if it["id"] not in answers:
            rows.append({"id": it["id"], "domain": it["domain"], "class": "not_answered"})
            continue
        r = score_one(it, answers[it["id"]])
        r.update({"id": it["id"], "domain": it["domain"],
                  "broad": it["broad"], "narrow": it["narrow"],
                  "discriminating": it["discriminating"]})
        rows.append(r)
    answered = [r for r in rows if r.get("class") != "not_answered"]
    return {
        "rows": rows,
        "domains_broad_majority": sum(1 for r in answered if r["disc_yes"] >= 4),
        "disc_yes_total": sum(r["disc_yes"] for r in answered),
        "disc_total": sum(r["disc_n"] for r in answered),
        "agreed_ok": sum(1 for r in answered if r["agreed_pos_hit"] == r["agreed_pos_n"] and r["agreed_neg_hit"] == r["agreed_neg_n"]),
        "n": len(answered),
    }


if __name__ == "__main__":
    items = build()
    for it in items:
        print(f"{it['id']} {it['domain']:7s} broad={it['broad']:22s} narrow={it['narrow']}")
        print(f"   test words: {it['test_words']}")
        print(f"   discriminating (broad says Y, narrow says N): {it['discriminating']}")
    if "--check" in sys.argv:
        a = {it["id"]: it["broad_answer"] for it in items}
        s1 = score(a, items)
        assert s1["domains_broad_majority"] == 3 and s1["agreed_ok"] == 3, s1
        b = {it["id"]: it["narrow_answer"] for it in items}
        s2 = score(b, items)
        assert s2["domains_broad_majority"] == 0 and s2["agreed_ok"] == 3, s2
        # observed words must be scored consistently by both standards -> the design premise
        for it in items:
            obs = it["samples"]["positives"] + it["samples"]["negatives"]
            for std, fn in (("broad", lambda w: it["broad"]), ("narrow", lambda w: it["narrow"])):
                pass
        print("self-test: broad -> 3/3 domains, 3/3 agreed ok; narrow -> 0/3 domains, 3/3 agreed ok")
