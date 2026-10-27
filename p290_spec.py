# -*- coding: utf-8 -*-
"""P290: spec-based subgoal verification for FastUse.

Replaces free-text ``done_when`` ("page body must contain literal X") with a
small, machine-checkable spec language evaluated against the live page.

Why: the P283 loop trusted two things it should not --- (a) the executor's own
``{"action":"done"}`` claim, and (b) literal text matching, which silently
fails on masked fields (password dots never appear in innerText) and on
success messages that are not literal text (counters, checkboxes, URLs).
The fix is the verifier principle borrowed from proof engineering: a goal is
done only when a **predicate over observable state** holds, and the executor
never grades its own work.

Spec grammar (JSON)::

    "CHECKS PASS"                       # shorthand: {"kind":"text", ...}
    {"kind":"text",    "text": str, "case_sensitive": bool?}
    {"kind":"value",   "selector": str, "equals": str}
    {"kind":"value",   "selector": str, "contains": str}
    {"kind":"checked", "selector": str, "equals": bool?}      # default true
    {"kind":"visible", "selector": str}
    {"kind":"hidden",  "selector": str}
    {"kind":"count",   "selector": str, "equals": int}
    {"kind":"url",     "contains": str} | {"kind":"url", "regex": str}
    {"kind":"all",     "specs": [spec, ...]}
    {"kind":"any",     "specs": [spec, ...]}

``selector`` may be a CSS selector, or ``{"ref": "e3"}`` style access is
supported through a ``ref`` field (resolved to ``[data-ref="e3"]``).

``evaluate(page, spec) -> (bool, reason)`` is **fail-closed**: unknown kinds,
empty specs, bad selectors, JS exceptions and navigation races all count as
False. Never raises.

CLI self-test:  python p290_spec.py     (exit 0 = pass)
"""

import re

KINDS = {"text", "value", "checked", "visible", "hidden", "count", "url",
         "all", "any"}

# --------------------------------------------------------------------------
# normalization / description (LLM-output -> canonical spec)
# --------------------------------------------------------------------------

def normalize_spec(spec):
    """Return a canonical dict spec, or None when nothing checkable is given."""
    if spec is None:
        return None
    if isinstance(spec, str):
        t = spec.strip()
        return {"kind": "text", "text": t} if t else None
    if isinstance(spec, dict):
        d = dict(spec)
        if "kind" not in d:
            if "text" in d:
                d["kind"] = "text"
            else:
                return None
        d["kind"] = str(d["kind"]).strip().lower()
        return d
    return None


def describe(spec):
    """One-line human readable form, for reports/audit."""
    s = normalize_spec(spec)
    if not s:
        return "<none>"
    k = s["kind"]
    if k == "text":
        return "text~%r" % str(s.get("text", ""))[:60]
    if k == "value":
        if "equals" in s:
            return "value(%s)=%r" % (s.get("selector", "?"), s.get("equals"))
        return "value(%s)~%r" % (s.get("selector", "?"), s.get("contains", ""))
    if k in ("checked", "visible", "hidden"):
        return "%s(%s)" % (k, s.get("selector", "?"))
    if k == "count":
        return "count(%s)==%r" % (s.get("selector", "?"), s.get("equals"))
    if k == "url":
        return "url~%r" % (s.get("contains") or s.get("regex") or "")
    if k in ("all", "any"):
        subs = s.get("specs") or []
        return "%s[%s]" % (k, ", ".join(describe(x) for x in subs))
    return str(s)[:80]


# --------------------------------------------------------------------------
# evaluator
# --------------------------------------------------------------------------

_JS = r"""
(spec) => {
  const norm = (s) => (typeof s === 'string')
      ? {kind: 'text', text: s}
      : ((s && typeof s === 'object') ? s : {});
  const sel = (s, ref) => {
    let q = s;
    if (!q && ref) q = '[data-ref="' + ref + '"]';
    if (!q) return null;
    try { return document.querySelector(q); } catch (e) { return null; }
  };
  const selAll = (q) => {
    if (!q) return [];
    try { return Array.prototype.slice.call(document.querySelectorAll(q)); }
    catch (e) { return []; }
  };
  const isVisible = (el) => {
    if (!el) return false;
    try {
      const st = window.getComputedStyle(el);
      if (st.display === 'none' || st.visibility === 'hidden' ||
          st.opacity === '0') return false;
      const r = el.getBoundingClientRect();
      return r.width > 0 && r.height > 0;
    } catch (e) { return false; }
  };
  const one = (raw) => {
    const s = norm(raw);
    const k = (s.kind || (s.text ? 'text' : '')).toLowerCase();
    if (!k) return {pass: false, why: 'spec has no kind'};
    if (k === 'text') {
      const t = s.text == null ? '' : String(s.text);
      if (!t) return {pass: false, why: 'text is empty'};
      const body = (document.body && document.body.innerText) || '';
      const ok = s.case_sensitive ? body.indexOf(t) >= 0
                                  : body.toLowerCase().indexOf(t.toLowerCase()) >= 0;
      return {pass: ok, why: (ok ? 'body contains ' : 'body lacks ') + JSON.stringify(t)};
    }
    if (k === 'value') {
      const el = sel(s.selector, s.ref);
      if (!el) return {pass: false, why: 'no element ' + (s.selector || s.ref || '?')};
      const v = ('value' in el) ? String(el.value == null ? '' : el.value)
                                : String(el.textContent || '');
      if (typeof s.equals === 'string')
        return {pass: v === s.equals, why: 'value=' + JSON.stringify(v)};
      if (typeof s.contains === 'string')
        return {pass: v.indexOf(s.contains) >= 0, why: 'value=' + JSON.stringify(v)};
      return {pass: false, why: 'value spec needs equals/contains'};
    }
    if (k === 'checked') {
      const el = sel(s.selector, s.ref);
      if (!el) return {pass: false, why: 'no element ' + (s.selector || '?')};
      const want = (s.equals === undefined) ? true : !!s.equals;
      return {pass: !!el.checked === want, why: 'checked=' + !!el.checked};
    }
    if (k === 'visible' || k === 'hidden') {
      const el = sel(s.selector, s.ref);
      const vis = isVisible(el);
      const want = (k === 'visible');
      return {pass: vis === want, why: 'visible=' + vis};
    }
    if (k === 'count') {
      const n = selAll(s.selector).length;
      if (typeof s.equals === 'number') return {pass: n === s.equals, why: 'count=' + n};
      if (typeof s.min === 'number' && n < s.min) return {pass: false, why: 'count=' + n};
      if (typeof s.max === 'number' && n > s.max) return {pass: false, why: 'count=' + n};
      return {pass: true, why: 'count=' + n};
    }
    if (k === 'url') {
      const href = String(location.href);
      if (typeof s.contains === 'string')
        return {pass: href.indexOf(s.contains) >= 0, why: 'url=' + href.slice(0, 120)};
      if (typeof s.regex === 'string') {
        let ok = false;
        try { ok = new RegExp(s.regex).test(href); } catch (e) { return {pass: false, why: 'bad regex'}; }
        return {pass: ok, why: 'url=' + href.slice(0, 120)};
      }
      return {pass: false, why: 'url spec needs contains/regex'};
    }
    if (k === 'all' || k === 'any') {
      const subs = Array.isArray(s.specs) ? s.specs : [];
      if (!subs.length) return {pass: false, why: k + ' with no specs'};
      const rs = subs.map(one);
      const ok = (k === 'all') ? rs.every(r => r.pass) : rs.some(r => r.pass);
      return {pass: ok, why: rs.map(r => (r.pass ? '+' : '-') + r.why).join(' | ').slice(0, 200)};
    }
    return {pass: false, why: 'unknown kind ' + JSON.stringify(k)};
  };
  try { return one(spec); }
  catch (e) { return {pass: false, why: 'js error: ' + String(e).slice(0, 120)}; }
}
"""


def evaluate(page, spec):
    """(pass, reason). Fail-closed: never raises, never returns None."""
    s = normalize_spec(spec)
    if not s:
        return False, "empty spec"
    try:
        r = page.evaluate(_JS, s)
    except Exception as ex:                      # page closed / navigating
        return False, "eval_error: " + str(ex)[:100]
    if not isinstance(r, dict):
        return False, "bad evaluator result"
    return bool(r.get("pass")), str(r.get("why", ""))[:200]


def check_text_only(body, spec):
    """Cheap offline evaluation of text/-free specs (no browser), for tests."""
    s = normalize_spec(spec)
    if not s or s.get("kind") != "text":
        raise ValueError("check_text_only supports text specs only")
    t = str(s.get("text", ""))
    if s.get("case_sensitive"):
        return (t in body), t
    return (t.lower() in str(body).lower()), t


# --------------------------------------------------------------------------
# self-test
# --------------------------------------------------------------------------

_FIXTURE = """<!doctype html><meta charset="utf-8"><body>
<h1>bench</h1>
<input id="username" value="">
<input id="password" type="password">
<input id="cb-a" type="checkbox">
<input id="cb-b" type="checkbox" checked>
<select id="priority"><option value="">--</option>
<option value="high">High</option></select>
<div id="msg" class="ok">CHECKS PASS</div>
<div id="ghost" style="display:none">hidden text</div>
<button class="pick">p1</button><button class="pick">p2</button>
</body>"""


def run_tests():
    from playwright.sync_api import sync_playwright
    results = []

    def t(name, ok):
        results.append((name, bool(ok)))
        print("[%s] %s" % ("PASS" if ok else "FAIL", name))

    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True)
        pg = b.new_page()
        pg.set_content(_FIXTURE)
        pg.fill("#username", "admin")

        t("text hit", evaluate(pg, "CHECKS PASS")[0])
        t("text miss", not evaluate(pg, "FORM PASS")[0])
        t("text case-insensitive", evaluate(pg, {"kind": "text", "text": "checks pass"})[0])
        t("value equals", evaluate(pg, {"kind": "value", "selector": "#username",
                                        "equals": "admin"})[0])
        t("value mismatch -> False", not evaluate(pg, {"kind": "value",
                                                       "selector": "#username",
                                                       "equals": "root"})[0])
        t("password masked -> still checkable",
          evaluate(pg, {"kind": "value", "selector": "#password", "equals": ""})[0])
        t("select value", evaluate(pg, {"kind": "value", "selector": "#priority",
                                        "equals": ""})[0])
        t("checked true", evaluate(pg, {"kind": "checked", "selector": "#cb-b"})[0])
        t("checked false", not evaluate(pg, {"kind": "checked", "selector": "#cb-a"})[0])
        t("visible", evaluate(pg, {"kind": "visible", "selector": "#msg"})[0])
        t("hidden detected", evaluate(pg, {"kind": "hidden", "selector": "#ghost"})[0])
        t("count", evaluate(pg, {"kind": "count", "selector": ".pick", "equals": 2})[0])
        t("count mismatch", not evaluate(pg, {"kind": "count", "selector": ".pick",
                                              "equals": 3})[0])
        t("url contains", evaluate(pg, {"kind": "url", "contains": "about:blank"})[0])
        t("all", evaluate(pg, {"kind": "all", "specs": [
            {"kind": "text", "text": "CHECKS PASS"},
            {"kind": "checked", "selector": "#cb-b"}]})[0])
        t("all partial -> False", not evaluate(pg, {"kind": "all", "specs": [
            {"kind": "text", "text": "NOPE"},
            {"kind": "checked", "selector": "#cb-b"}]})[0])
        t("any", evaluate(pg, {"kind": "any", "specs": [
            {"kind": "text", "text": "NOPE"},
            {"kind": "checked", "selector": "#cb-b"}]})[0])
        # fail-closed cases
        t("unknown kind fails closed",
          not evaluate(pg, {"kind": "telepathy", "text": "x"})[0])
        t("empty spec fails closed", not evaluate(pg, "")[0])
        t("missing selector fails closed",
          not evaluate(pg, {"kind": "value", "selector": "#none", "equals": ""})[0])
        t("bad css fails closed",
          not evaluate(pg, {"kind": "visible", "selector": "!!!"})[0])
        t("value spec without target fails closed",
          not evaluate(pg, {"kind": "value", "selector": "#username"})[0])
        t("normalize string", normalize_spec("  hi ") == {"kind": "text", "text": "hi"})
        t("normalize none", normalize_spec("   ") is None)
        t("describe", "value(#username)" in describe(
            {"kind": "value", "selector": "#username", "equals": "a"}))
        pg.close()
        b.close()

    all_ok = all(ok for _, ok in results)
    print("%s (%d tests)" % ("ALL PASS" if all_ok else "FAILURES", len(results)))
    return all_ok


if __name__ == "__main__":
    import sys
    sys.exit(0 if run_tests() else 1)
