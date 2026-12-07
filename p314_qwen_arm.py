"""P314 Qwen arm: 16 independent requests to a local Qwen2.5-7B (llama-server).

Each item is its own request with a fresh message list, so no item can see
another item's samples.

Run:  python p314_qwen_arm.py
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p314_harness as H  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(ROOT, "p314_qwen_arm.json")
URL = "http://127.0.0.1:8089/v1/chat/completions"
SYSTEM = "You answer with a JSON array of integers and nothing else."

items = H.build()
answers, raw = {}, {}

for it in items:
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
    print(f"{it['id']} stated={answers[it['id']]} (shortest {it['answer_shortest_shadow']}, "
          f"full {it['answer_full_rule']})")

result = H.score(answers, items)
json.dump({"model": "qwen2.5-7b-instruct-q4_k_m via llama.cpp b10516 -ngl 99",
           "answers": answers, "raw": raw, "score": result},
          open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print()
print("counts:", result["counts"])
for k in ("P314-1", "P314-2", "P314-3"):
    print(k, result[k]["verdict"], "|", result[k]["actual"])
print(f"-> {OUT}")
