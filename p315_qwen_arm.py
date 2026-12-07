"""P315 Qwen arm: 60 independent requests (3 moduli x 4 rules x 5 windows).

One request per item, fresh message list each time, temperature 0, seed 42 —
the same protocol as P314 so the two are comparable.

Run:  python p315_qwen_arm.py
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p315_harness as H  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "p315_qwen_arm.json")
URL = "http://127.0.0.1:8089/v1/chat/completions"
SYSTEM = "You answer with a JSON array of integers and nothing else."

items = H.build()
answers, raw = {}, {}

for i, it in enumerate(items, 1):
    body = json.dumps({
        "messages": [{"role": "system", "content": SYSTEM},
                     {"role": "user", "content": it["prompt"]}],
        "temperature": 0.0, "max_tokens": 200, "seed": 42,
    }).encode("utf-8")
    req = urllib.request.Request(URL, data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        print(f"server unreachable at {it['id']}: {exc}")
        raise SystemExit(1)
    text = data["choices"][0]["message"]["content"]
    raw[it["id"]] = text
    m = re.search(r"\[[^\]]*\]", text)
    vals = []
    if m:
        try:
            vals = json.loads(m.group(0))
        except json.JSONDecodeError:
            vals = [int(v) for v in re.findall(r"\d+", m.group(0))]
    answers[it["id"]] = [int(v) for v in vals if isinstance(v, (int, float))]
    cls = H.classify(it, answers[it["id"]])[0]
    print(f"[{i:>2}/60] {it['id']} m={it['m']} win={len(it['window'])} "
          f"stated={answers[it['id']]} {cls}")

result = H.score(answers, items)
json.dump({"model": "qwen2.5-7b-instruct-q4_k_m via llama.cpp b10516 -ngl 99",
           "answers": answers, "raw": raw, "score": result},
          open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print()
for m, v in result["by_modulus"].items():
    print(f"m={m}: {v}")
print("aggregate:", result["aggregate"])
print(f"-> {OUT}")
