# -*- coding: utf-8 -*-
"""P290 loop test: run the FastUse loop with a scripted (no-LLM) executor.

Proves three behaviours that the old string-matching loop could not provide:

  1. a subgoal is declared done only when its **spec** holds (verified);
  2. the executor's own {"action":"done"} is **refuted** when the spec fails;
  3. reflex-tier fills are accepted by the claims gate (mechanical tier) and
     verified against the DOM value afterwards.

The LLM is stubbed with a hand-written executor for the deterministic
P282 test bench, so this runs offline and deterministically.

Run:  python p290_loop_test.py     (exit 0 = pass)
"""

import json
import os
import re
import sys

try:
    import playwright  # noqa: F401
except ImportError:                       # pragma: no cover
    print("SKIP: playwright not installed")
    sys.exit(0)

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "fastuse"))
sys.path.insert(0, ROOT)

import fastuse                              # noqa: E402

PLAN_TMPL = {
    "subgoals": [
        {"goal": "用 admin/admin123 登录",
         "done_when": {"kind": "text", "text": "欢迎回来"}},
    ]
}

_REF = re.compile(r'\[(e\d+)\] \w+ "[^"]*?id=([\w-]+)')


def _refs(text):
    return {m.group(2): m.group(1) for m in _REF.finditer(text)}


def fake_llm(messages, max_tokens=None):
    if messages and "规划器" in str(messages[0].get("content", "")):
        return json.dumps(PLAN_TMPL), 1
    text = messages[-1]["content"]
    if isinstance(text, list):
        text = text[-1].get("text", "")
    refs = _refs(text)
    lines = text.splitlines()

    def line_of(ref):
        for ln in lines:
            if ln.startswith("[" + ref + "]"):
                return ln
        return ""

    if "username" in refs and 'value=""' in line_of(refs["username"]):
        return json.dumps({"actions": [
            {"action": "fill", "ref": refs["username"], "text": "admin",
             "claims": ["登录"]}]}), 1
    if "password" in refs and 'value=""' in line_of(refs["password"]):
        return json.dumps({"actions": [
            {"action": "fill", "ref": refs["password"], "text": "admin123",
             "claims": ["登录"]}]}), 1
    if "login-btn" in refs:
        return json.dumps({"actions": [
            {"action": "click", "ref": refs["login-btn"],
             "claims": ["欢迎回来"]}]}), 1
    return json.dumps({"actions": [{"action": "done"}]}), 1


def main():
    fastuse.llm = fake_llm
    fastuse.CFG["max_subgoal_tries"] = 4
    out = os.path.join(ROOT, "p290_loop_report.json")
    rep = fastuse.run_local_site("登录测试站", 20, out)
    checks = []
    checks.append(("subgoal verified done", rep["subgoals_done"] == 1))
    checks.append(("spec checks recorded", len(rep["spec_checks"]) >= 3))
    checks.append(("done was verified, not self-reported",
                   rep["refuted_done"] == 0))
    checks.append(("no spec missing", rep["spec_missing"] == 0))
    checks.append(("reflex fill executed & verified",
                   rep["reflex_verified"] >= 1 or rep["actions_verified"] >= 2))

    # second pass: wrong spec -> executor's done claim must be REFUTED
    PLAN_TMPL["subgoals"][0]["done_when"] = {"kind": "text",
                                             "text": "NEVER-APPEARS"}
    rep2 = fastuse.run_local_site("登录测试站", 20, out)
    checks.append(("bad spec -> done claim refuted", rep2["refuted_done"] >= 1))
    checks.append(("bad spec -> subgoal not counted done",
                   rep2["subgoals_done"] == 0))

    failed = 0
    for name, ok in checks:
        print("[%s] %s" % ("PASS" if ok else "FAIL", name))
        failed += (0 if ok else 1)
    print("%s (%d checks)" % ("ALL PASS" if not failed else "FAILURES",
                              len(checks)))
    return failed == 0


if __name__ == "__main__":
    sys.exit(0 if main() else 1)

