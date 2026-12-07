"""P318 Qwen arm: 4 independent requests.

Run:  python p318_qwen_arm.py
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p318_harness as H  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))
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
    mm = re.search(r"\[[^\]]*\]", text)
    vals = []
    if mm:
        try:
            vals = json.loads(mm.group(0))
        except json.JSONDecodeError:
            vals = [int(v) for v in re.findall(r"\d+", mm.group(0))]
    answers[it["id"]] = [int(v) for v in vals if isinstance(v, (int, float))]
    r = H.score_one(it, answers[it["id"]])
    print(f"{it['id']} stated={r['stated']} full={r['is_full_class']} "
          f"trunc={r['is_truncation']} size={r['size']}")

result = H.score(answers, items)
json.dump({"model": "qwen2.5-7b-instruct-q4_k_m via llama.cpp b10516 -ngl 99",
           "answers": answers, "raw": raw, "score": result},
          open(os.path.join(ROOT, "p318_qwen_arm.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print()
print("full class:", result["n_full_class"], "/4 | contains truncation:",
      result["n_contains_truncation"], "/4 | consistent:", result["n_consistent"], "/4")
print("sizes:", result["sizes"])
