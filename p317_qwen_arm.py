"""P317 Qwen arm: 10 independent requests (5 spacings x 2 directions).

Run:  python p317_qwen_arm.py
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p317_harness as H  # noqa: E402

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
    print(f"{it['id']} s={it['spacing']} {it['direction']:9s} stated={answers[it['id']]} "
          f"{H.classify(it, answers[it['id']])[0]}")

result = H.score(answers, items)
json.dump({"model": "qwen2.5-7b-instruct-q4_k_m via llama.cpp b10516 -ngl 99",
           "answers": answers, "raw": raw, "score": result},
          open(os.path.join(ROOT, "p317_qwen_arm.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print()
print("H1 total", result["H1_total"], "| fwd", result["H1_forward"],
      "| bwd", result["H1_backward"], "| contra", result["contra"])
print("by spacing:", result["by_spacing"])
