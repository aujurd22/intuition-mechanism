"""P322: run the 7 P318/P319 decision cells on a second model family.

Prompts are taken verbatim from the committed item files, so the only variable is
the model. Captures both the final answer and the reasoning trace.

Run:  python p322_qwen4_arm.py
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


def load_items(name):
    return {it["id"]: it for it in json.load(open(os.path.join(ROOT, name), encoding="utf-8"))}


c_items = load_items("p318_items.json")
s_items = load_items("p319_items.json")
dial_c = {a["id"]: a["answer"] for a in
          json.load(open(os.path.join(ROOT, "p318_dialogue_arm.json"), encoding="utf-8"))["parsed"]}
dial_s = {a["id"]: a["answer"] for a in
          json.load(open(os.path.join(ROOT, "p319_dialogue_arm.json"), encoding="utf-8"))["parsed"]}

work = []
for cid, it in c_items.items():
    work.append({"id": cid, "kind": "C", "prompt": it["prompt"], "m": it["m"],
                 "full": sorted(it["full_class"]), "trunc": sorted(it["truncation"]),
                 "trunc_key": cid.replace("P318-", "")})
for sid, it in s_items.items():
    work.append({"id": sid, "kind": "S", "prompt": it["prompt"], "m": it["m"],
                 "full": sorted(it["full_class"]), "observed": sorted(it["observed_positives"]),
                 "trunc_key": sid.replace("P319-", "")})

results = []
for w in work:
    body = json.dumps({
        "messages": [{"role": "system", "content": SYSTEM},
                     {"role": "user", "content": w["prompt"]}],
        "temperature": 0.0, "max_tokens": 600,
    }).encode("utf-8")
    req = urllib.request.Request(URL, data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=600) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        print(f"server unreachable at {w['id']}: {exc}")
        raise SystemExit(1)
    msg = data["choices"][0]["message"]
    content = msg.get("content") or ""
    reasoning = msg.get("reasoning_content") or ""
    m = w["m"]
    arr = re.findall(r"\[[^\]]*\]", content)
    vals = []
    if arr:
        try:
            vals = json.loads(arr[-1])
        except json.JSONDecodeError:
            vals = [int(v) for v in re.findall(r"\d+", arr[-1])]
    stated = sorted({int(v) for v in vals if 0 <= int(v) <= m - 1})

    is_full = stated == w["full"]
    if w["kind"] == "C":
        is_trunc = stated == w["trunc"]
        other = None
    else:
        is_trunc = stated == w["observed"]
        other = None
    # does the trace name a modulus?
    trace_mod = bool(re.search(r"\bmod\s*\d+|\bmodulo\s*\d+|multiples? of \d+|every \d+|step of \d+", reasoning, re.I))

    dial = dial_c.get(w["trunc_key"]) if w["kind"] == "C" else dial_s.get(w["trunc_key"])
    agree = (sorted(dial) == stated) if dial is not None else None

    results.append({
        "id": w["id"], "kind": w["kind"], "stated": stated,
        "full_class": w["full"], "is_full": is_full, "is_alternative": is_trunc,
        "trace_names_modulus": trace_mod, "dialogue_answer": dial, "agrees": agree,
        "content": content, "reasoning": reasoning,
    })
    print(f"{w['id']:9s} stated={str(stated):26s} full={is_full!s:5s} "
          f"alt={is_trunc!s:5s} trace_mod={trace_mod!s:5s} agree={agree}")

c_cells = [r for r in results if r["kind"] == "C"]
s_cells = [r for r in results if r["kind"] == "S"]
summary = {
    "n_c_full": sum(1 for r in c_cells if r["is_full"]),
    "n_c": len(c_cells),
    "n_s_full": sum(1 for r in s_cells if r["is_full"]),
    "n_s": len(s_cells),
    "n_agree": sum(1 for r in results if r["agrees"]),
    "n": len(results),
    "n_trace_mod": sum(1 for r in results if r["trace_names_modulus"]),
}
json.dump({"model": "Qwen4-35B-A3B-GSQ-RCO-IQ2_S via llama.cpp b13047, temp 0, max_tokens 600",
           "date": "2026-12-08", "results": results, "summary": summary},
          open(os.path.join(ROOT, "p322_qwen4_arm.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print()
print("C cells full class:", summary["n_c_full"], "/", summary["n_c"])
print("S cells full class:", summary["n_s_full"], "/", summary["n_s"])
print("agreement with dialogue arm:", summary["n_agree"], "/", summary["n"])
print("traces naming a modulus:", summary["n_trace_mod"], "/", summary["n"])
