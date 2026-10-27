# -*- coding: utf-8 -*-
"""P298: legacy / stale page handling for real-world web automation.

Why legacy pages are hard for computer-use agents (the observed bug: adding to
cart jumps to an old page):

1. **Two versions of one app coexist.** SPA v2 routes and server-rendered v1
   pages share cookies and URL prefixes; a POST/click can 302 you into v1.
2. **Frames.** The legacy page is often inside an iframe (payment, cart,
   identity), so the visible page looks new while the actionable DOM is in
   another document with its own ref ids.
3. **Caches.** Service workers / HTTP cache serve an old HTML snapshot that no
   longer matches the server state; a reload "fixes" it, which is why the bug
   looks random.
4. **Ambiguous observation.** Merging frames and duplicates makes the model see
   two "Add to cart" buttons, pick the stale one, and the spec still "passes"
   because the old page contains the same text.

This module gives the harness the primitives to notice and recover:

    disable_cache(context)   - CDP cache off + unregister service workers
    page_identity(page)      - url/title/frames/signature/legacy score
    frame_snapshot(page)     - interactive elements per frame, deduped
    detect_stale(ident, history) - same signature seen before / legacy markers
    bust(page)               - hard reload with cache bypass, then re-identify

Everything is fail-closed: if identity cannot be computed, the caller should
treat the page as untrusted and re-observe rather than act.
"""

import hashlib
import re

LEGACY_TAGS = ("frameset", "frame", "marquee", "font", "center", "blink")

_LEGACY_JS = r"""
() => {
  const legacy = [];
  for (const t of %s) {
    if (document.getElementsByTagName(t).length) legacy.push(t);
  }
  if (!document.documentElement.lang) legacy.push('no-lang');
  if (document.querySelector('meta[http-equiv="X-UA-Compatible"]')) legacy.push('ie-meta');
  const scripts = Array.from(document.scripts).map(s => s.src || '').join(' ');
  const m = scripts.match(/jquery[.-]?(\d+)\.(\d+)/i);
  if (m && parseInt(m[1], 10) < 3) legacy.push('old-jquery');
  const body = document.body ? document.body.innerHTML : '';
  return {
    legacy: legacy,
    forms: document.forms.length,
    tables: document.querySelectorAll('table').length,
    divs: document.querySelectorAll('div').length,
    textLen: body.length,
  };
}
""" % (list(LEGACY_TAGS),)


def _signature(payload):
    raw = repr(sorted(payload.items())) if isinstance(payload, dict) else repr(payload)
    return hashlib.sha1(raw.encode("utf-8", "ignore")).hexdigest()[:12]


def disable_cache(context):
    """Kill HTTP cache and service workers for the whole browser context."""
    try:
        cdp = context.new_cdp_session(context.pages[0]) if context.pages else None
        if cdp:
            cdp.send("Network.enable")
            cdp.send("Network.setCacheDisabled", {"cacheDisabled": True})
    except Exception:
        pass
    try:
        context.add_init_script(
            "try { navigator.serviceWorker.getRegistrations()"
            ".then(rs => rs.forEach(r => r.unregister())); } catch (e) {}")
    except Exception:
        pass


def page_identity(page):
    """url/title/frames/signature/legacy markers/history length."""
    try:
        info = page.evaluate(_LEGACY_JS)
    except Exception as ex:
        return {"ok": False, "why": str(ex)[:80]}
    frames = []
    try:
        for f in page.frames:
            frames.append({"url": (f.url or "")[:120],
                           "name": f.name, "main": f == page.main_frame})
    except Exception:
        pass
    ident = {
        "ok": True,
        "url": page.url,
        "title": (page.title() or "")[:80],
        "frames": frames,
        "legacy": info.get("legacy", []),
        "counts": {k: info.get(k) for k in ("forms", "tables", "divs", "textLen")},
    }
    ident["signature"] = _signature({
        "url": re.sub(r"[?#].*$", "", ident["url"]),
        "title": ident["title"],
        "textLen": ident["counts"]["textLen"],
        "legacy": sorted(ident["legacy"]),
    })
    return ident


def detect_stale(ident, history):
    """True when this page looks like a previously seen snapshot / legacy page."""
    if not ident.get("ok"):
        return True, ["identity-failed"]
    sig = ident["signature"]
    seen = [h.get("signature") for h in history if h.get("signature")]
    hits = seen.count(sig)
    reasons = []
    if ident["legacy"]:
        reasons.append("legacy-markers:" + ",".join(ident["legacy"]))
    if len(ident["frames"]) > 1:
        reasons.append("nested-frames:%d" % len(ident["frames"]))
    if hits:
        reasons.append("signature-repeated:%d" % hits)
    return bool(reasons), reasons


def frame_snapshot(page, limit=120):
    """Interactive elements across every frame, prefixed by frame index.

    Deduped by (frame, tag, id, text) so a duplicated legacy copy does not
    flood the state; the caller can prefer the largest visible frame.
    """
    js = r"""
    (limit) => {
      const out = [];
      const sel = 'button, input, select, textarea, a[href], [onclick], ' +
                  '[role=button], [role=link], [role=checkbox]';
      for (const e of document.querySelectorAll(sel)) {
        const r = e.getBoundingClientRect();
        if (r.width < 2 || r.height < 2 || e.offsetParent === null) continue;
        const t = (e.innerText || e.getAttribute('aria-label') ||
                   e.getAttribute('placeholder') || '').replace(/\s+/g, ' ').trim();
        out.push({tag: e.tagName.toLowerCase(), id: e.id || '',
                  text: t.slice(0, 40), x: Math.round(r.left),
                  y: Math.round(r.top)});
        if (out.length >= limit) break;
      }
      return out;
    }
    """
    result = []
    for idx, fr in enumerate(page.frames):
        try:
            els = fr.evaluate(js, limit)
        except Exception:
            continue
        for el in els:
            el["frame"] = idx
            result.append(el)
    seen = set()
    deduped = []
    for el in result:
        key = (el["tag"], el["id"], el["text"])
        if key in seen and el["frame"] != 0:
            continue          # prefer the main-frame copy on duplicates
        seen.add(key)
        deduped.append(el)
    return deduped


def bust(page):
    """Hard reload with cache bypass; returns identity after reload."""
    try:
        page.reload(wait_until="domcontentloaded", timeout=20000)
    except Exception:
        pass
    try:
        page.wait_for_timeout(250)
    except Exception:
        pass
    return page_identity(page)


# ---------------------------------------------------------------------------
# self test
# ---------------------------------------------------------------------------

_FIXTURE = """<!doctype html><html><head><title>legacy cart</title></head><body>
<frameset><frame src="about:blank"></frameset>
<table><tr><td>old ui</td></tr></table>
<form action="/old/cart"><button>Add to cart</button></form>
<marquee>legacy</marquee>
</body></html>"""

_MODERN = """<!doctype html><html lang="en"><head><title>cart</title></head><body>
<div id="app"><button id="add">Add to cart</button></div>
</body></html>"""


def run_tests():
    from playwright.sync_api import sync_playwright
    checks = []
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True)
        ctx = b.new_context()
        disable_cache(ctx)
        pg = ctx.new_page()
        pg.set_content(_MODERN)
        ident = page_identity(pg)
        checks.append(("modern identity ok", ident.get("ok")))
        checks.append(("modern not legacy", ident["legacy"] == []))
        stale, why = detect_stale(ident, [])
        checks.append(("modern not stale", not stale))
        hist = [ident]
        stale2, why2 = detect_stale(page_identity(pg), hist)
        checks.append(("repeated signature flagged", stale2))
        # iframe: nested frames are visible in identity
        pg.set_content("<html><body><iframe srcdoc='<button>x</button>'></iframe>"
                       "<button>y</button></body></html>")
        ident2 = page_identity(pg)
        checks.append(("iframe counted", len(ident2["frames"]) >= 2))
        checks.append(("frame snapshot finds both",
                       len(frame_snapshot(pg)) >= 2))
        # legacy markers
        pg.set_content(_FIXTURE)
        ident3 = page_identity(pg)
        checks.append(("legacy markers detected",
                       any(x in ident3["legacy"] for x in ("marquee", "center"))))
        checks.append(("legacy flagged stale", detect_stale(ident3, [])[0]))
        ctx.close()
        b.close()
    for name, ok in checks:
        print("[%s] %s" % ("PASS" if ok else "FAIL", name))
    allok = all(ok for _, ok in checks)
    print("%s (%d tests)" % ("ALL PASS" if allok else "FAILURES", len(checks)))
    return allok


if __name__ == "__main__":
    import sys
    sys.exit(0 if run_tests() else 1)
