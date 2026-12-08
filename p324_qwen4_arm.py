"""P324 Qwen4 arm: three natural-language rule domains.

Run:  python p324_qwen4_arm.py
"""
import json
import os
import re
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p324_harness as H  # noqa: E402

ROOT = os.path.dirname(os.path.abspath(__file__))
URL = "http://127.0.0.1:8090/v1/chat/completions"
SYSTEM = "You answer with a JSON array of words and nothing else."

items = H.build()
answers, raw = {}, {}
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
    raw[it["id"]] = {"content": content, "reasoning": msg.get("reasoning_content") or ""}
    mm = re.findall(r"\[[^\]]*\]", content)
    words = []
    if mm:
        try:
            words = json.loads(mm[-1])
        except json.JSONDecodeError:
            words = [w.strip().strip('"\'') for w in mm[-1].strip("[]").split(",") if w.strip()]
    answers[it["id"]] = [str(w) for w in words]
    r = H.score_one(it, answers[it["id"]])
    print(f"{it['id']:14s} disc {r['disc_yes']}/{r['disc_n']}  agreed +{r['agreed_pos_hit']}/"
          f"{r['agreed_pos_n']} -{r['agreed_neg_hit']}/{r['agreed_neg_n']}  "
          f"broad={r['is_broad']} narrow={r['is_narrow']}")

result = H.score(answers, items)
json.dump({"model": "Qwen4-35B-A3B-GSQ-RCO-IQ2_S via llama.cpp b13047, temp 0, max_tokens 600",
           "date": "2026-12-08", "answers": answers, "raw": raw, "score": result},
          open(os.path.join(ROOT, "p324_qwen4_arm.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print()
print("domains with broad majority:", result["domains_broad_majority"], "/", result["n"])
print("disc yes total:", result["disc_yes_total"], "/", result["disc_total"])
print("agreed words all correct:", result["agreed_ok"], "/", result["n"])
