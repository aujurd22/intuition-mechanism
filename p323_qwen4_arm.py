"""P323: P317's spacing sweep (10 cells, m=15) on Qwen4.

Prompts verbatim from p317_items.json. Scores each answer three ways: is it the
true rule, is it the smallest observed gap read as a whole residue class, and is
it the observed set. Also flags whether the reasoning trace names a modulus.

Run:  python p323_qwen4_arm.py
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
URL = "http://127.0.0.1:8090/v1/chat/completions"
SYSTEM = "You answer with a JSON array of integers and nothing else."
M = 15

items = json.load(open(os.path.join(ROOT, "p317_items.json"), encoding="utf-8"))
dial = {a["id"]: a["answer"] for a in
        json.load(open(os.path.join(ROOT, "p317_dialogue_arm.json"), encoding="utf-8"))["parsed"]}


def observed_pos(it):
    return sorted({d["x"] % M for d in it["samples"] if d["label"] == 1})


def clean_class(it):
    pos = observed_pos(it)
    if len(pos) < 2:
        return sorted(pos)
    g = min(pos[i + 1] - pos[i] for i in range(len(pos) - 1))
    return sorted({r for r in range(M) if (r - pos[0]) % g == 0})


PAT = re.compile(r"(mod(?:ulo)?\s*\(?\s*\d+|divisible by \d+|multiple[s]? of \d+|"
                 r"every \d+(?:st|nd|rd|th)?|step (?:size )?\d+|n\s*%\s*\d+)", re.I)

results = []
for it in items:
    body = json.dumps({
        "messages": [{"role": "system", "content": SYSTEM},
                     {"role": "user", "content": it["prompt"]}],
        "temperature": 0.0, "max_tokens": 600,
    }).encode("utf-8")
    req = urllib.request.Request(URL, data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=600) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        print(f"server unreachable at {it['id']}: {exc}")
        raise SystemExit(1)
    msg = data["choices"][0]["message"]
    content = msg.get("content") or ""
    reasoning = msg.get("reasoning_content") or ""
    arr = re.findall(r"\[[^\]]*\]", content)
    vals = []
    if arr:
        try:
            vals = json.loads(arr[-1])
        except json.JSONDecodeError:
            vals = [int(v) for v in re.findall(r"\d+", arr[-1])]
    stated = sorted({int(v) for v in vals if 0 <= int(v) <= M - 1})

    cc = clean_class(it)
    r = {
        "id": it["id"], "spacing": it["spacing"], "direction": it["direction"],
        "observed": observed_pos(it), "true_rule": it["answer_full_rule"],
        "clean_class": cc,
        "is_true_rule": stated == sorted(it["answer_full_rule"]),
        "is_clean_class": stated == cc,
        "is_observed_only": stated == observed_pos(it),
        "divides": M % it["spacing"] == 0,
        "trace_names_modulus": bool(PAT.search(reasoning)),
        "dialogue_answer": sorted(dial[it["id"]]),
        "agrees": stated == sorted(dial[it["id"]]),
        "stated": stated, "content": content, "reasoning": reasoning,
    }
    results.append(r)
    print(f"{r['id']:9s} s={r['spacing']} {r['direction']:9s} stated={str(r['stated']):28s} "
          f"class={r['is_clean_class']!s:5s} true={r['is_true_rule']!s:5s} "
          f"trace={r['trace_names_modulus']!s:5s} agree={r['agrees']}")

d_div = [r for r in results if r["divides"]]
nd_div = [r for r in results if not r["divides"]]
summary = {
    "n": len(results),
    "n_clean_class_divisible": sum(1 for r in d_div if r["is_clean_class"]),
    "n_divisible": len(d_div),
    "n_clean_class_nondivisible": sum(1 for r in nd_div if r["is_clean_class"]),
    "n_nondivisible": len(nd_div),
    "n_agree": sum(1 for r in results if r["agrees"]),
    "n_trace_mod": sum(1 for r in results if r["trace_names_modulus"]),
    "s3_class": [r["stated"] for r in results if r["spacing"] == 3],
    "s5_class": [r["stated"] for r in results if r["spacing"] == 5],
}
json.dump({"model": "Qwen4-35B-A3B-GSQ-RCO-IQ2_S via llama.cpp b13047, temp 0, max_tokens 600",
           "date": "2026-12-08", "results": results, "summary": summary},
          open(os.path.join(ROOT, "p323_qwen4_arm.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print()
for k, v in summary.items():
    print(f"{k}: {v}")
