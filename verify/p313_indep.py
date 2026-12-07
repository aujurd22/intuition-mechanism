"""P313 independent recompute: are the P283 decision records externally evaluable?

Two models that differ by orders of magnitude (a frontier dialogue model and a
4-bit Qwen2.5-7B) were shown the same 6 blind items — state snapshot + subgoal,
with the recorded action withheld — and asked to pick the element ref. This
script recomputes both hit rates and the overlap of their error sets from the
stored arms.

It does not import any model. The point of the experiment is that a shared error
set is a property of the exam, not of the models: P186's meta-lesson
("cross-model identical errors = measurement bug signature") applied to our own
decision log.

Run:  python verify/p313_indep.py
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V = lambda name: json.load(open(os.path.join(ROOT, "verify", name), encoding="utf-8"))  # noqa: E731

key = {k["id"]: (k["answer_ref"], k["answer_action"]) for k in V("p313_key.json")}
dialogue = {a["id"]: (a["ref"], a["action"]) for a in V("p313_dialogue_arm.json")["parsed"]}
qwen = {a["id"]: (a["ref"], a["action"]) for a in V("p313_qwen_arm.json")["parsed"]}
blind = {b["id"]: b for b in V("p313_blind.json")}

ids = sorted(key)
d_hits = [i for i in ids if dialogue.get(i) == key[i]]
q_hits = [i for i in ids if qwen.get(i) == key[i]]
d_wrong = {i for i in ids if dialogue.get(i) != key[i]}
q_wrong = {i for i in ids if qwen.get(i) != key[i]}

# Two mechanical facts about derivability. Neither is a semantic judgement:
#   (a) ids 9/10/11 carry a byte-identical snapshot yet have three different
#       answers, so at most one of them can be read off the snapshot;
#   (b) id 3's snapshot shows both login inputs empty (`value=""`) while the
#       recorded answer clicks the submit button — the recorded step presupposes
#       two fills that the snapshot does not contain.
snap = {}
for i in ids:
    snap.setdefault(json.dumps(blind[i]["state"], ensure_ascii=False), []).append(i)
same_state_diff_answer = [g for g in snap.values()
                          if len(g) > 1 and len({key[i] for i in g}) > 1]

login_inputs_empty = all(
    any(line.startswith(f"[{r}]") and 'value=""' in line for line in blind[3]["state"])
    for r in ("e1", "e2"))

# Which items the audit judged derivable from their snapshot. This is a
# documented reading (see verifications/p313.json), not something the script
# derives; the checks below only hold the arms to it.
DERIVABLE = [4, 13]

checks = {
    "6 blind items, all with a recorded answer": len(ids) == 6 and all(key.values()),
    "dialogue model top-1 == 2/6": len(d_hits) == 2,
    "qwen2.5-7b top-1 == 2/6": len(q_hits) == 2,
    "error sets identical across the two models": d_wrong == q_wrong == {3, 9, 10, 11},
    "ids 9/10/11 share a byte-identical snapshot but have three different answers":
        same_state_diff_answer == [[9, 10, 11]],
    "id 3 snapshot shows both login inputs empty while the answer clicks submit":
        login_inputs_empty and key[3] == ("e3", "click"),
    "both models answer every derivable item, and only those":
        d_hits == q_hits == DERIVABLE,
}

print("id  answer            dialogue          qwen2.5-7b")
for i in ids:
    d = dialogue.get(i, ("?", "?"))
    q = qwen.get(i, ("?", "?"))
    print(f"{i:>2}  {str(key[i]):<17} {str(d)+('OK' if d == key[i] else 'X'):<17} "
          f"{str(q)+('OK' if q == key[i] else 'X')}")
print(f"dialogue hits {len(d_hits)}/6 {d_hits};  qwen hits {len(q_hits)}/6 {q_hits}")
print(f"shared errors {sorted(d_wrong & q_wrong)}")
print(f"identical snapshot, different answers: {same_state_diff_answer}")
print(f"id 3 login inputs still empty in snapshot: {login_inputs_empty}")
for name, ok in checks.items():
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}")

bad = [k for k, v in checks.items() if not v]
if bad:
    print(f"P313 INDEP: FAIL — {bad}")
    sys.exit(1)
print("P313 INDEP: PASS")
