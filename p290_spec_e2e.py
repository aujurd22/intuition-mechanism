# -*- coding: utf-8 -*-
"""P290 e2e: prove that spec verification fixes the masked-field blind spot.

P283 limitation (documented in README): ``done_when`` was matched against
``document.body.innerText``, so a filled password field could never be
verified --- innerText contains no value, only dots.  The same literal-text
trick also cannot see checkbox state or a URL change.

This script drives the deterministic P282 test bench with Playwright and
checks that (a) the old text match does fail where it used to, and (b) the
new spec predicate decides correctly.

Run:  python p290_spec_e2e.py      (exit 0 = pass)
"""

import functools
import http.server
import os
import sys
import threading

try:
    from playwright.sync_api import sync_playwright
except ImportError:                      # pragma: no cover
    print("SKIP: playwright not installed")
    sys.exit(0)

from p290_spec import evaluate

ROOT = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.join(ROOT, "p282_testsite")
PORT = 8778


def main():
    httpd = http.server.ThreadingHTTPServer(
        ("127.0.0.1", PORT),
        functools.partial(http.server.SimpleHTTPRequestHandler, directory=SITE))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    checks = []
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True)
            pg = b.new_page(viewport={"width": 1024, "height": 768})
            pg.goto(f"http://127.0.0.1:{PORT}/index.html")
            pg.wait_for_timeout(150)

            # --- 1. input values are invisible to innerText (masked or not);
            #        a value spec decides on the DOM property instead.
            pg.fill("#username", "bob-the-builder")
            pg.fill("#password", "admin123")
            body = pg.evaluate("document.body.innerText")
            checks.append(("old text match cannot see typed value",
                           "bob-the-builder" not in body))
            checks.append(("value spec sees password",
                           evaluate(pg, {"kind": "value", "selector":
                                         "#password",
                                         "equals": "admin123"})[0]))

            # --- 2. page-state spec: welcome text only after real login
            checks.append(("welcome absent before login",
                           not evaluate(pg, {"kind": "text",
                                             "text": "欢迎回来"})[0]))
            pg.fill("#username", "admin")
            pg.click("#login-btn")
            pg.wait_for_timeout(100)
            checks.append(("welcome present after login",
                           evaluate(pg, {"kind": "text",
                                         "text": "欢迎回来"})[0]))

            # --- 3. predicate conjunction over checkbox state
            pg.evaluate("show('checks')")
            pg.check("#cb-alpha")
            pg.check("#cb-delta")
            checks.append(("checkbox conjunction spec",
                           evaluate(pg, {"kind": "all", "specs": [
                               {"kind": "checked", "selector": "#cb-alpha"},
                               {"kind": "checked", "selector": "#cb-delta"},
                               {"kind": "checked", "selector": "#cb-beta",
                                "equals": False}]})[0]))
            checks.append(("checkbox spec rejects wrong combo",
                           not evaluate(pg, {"kind": "checked",
                                             "selector": "#cb-beta"})[0]))

            # --- 4. post-submit success line is literal text -> still works
            pg.click("#cb-submit")
            checks.append(("CHECKS PASS after submit",
                           evaluate(pg, {"kind": "text",
                                         "text": "CHECKS PASS"})[0]))

            # --- 5. table count spec (report screen rows)
            pg.evaluate("show('report')")
            checks.append(("row count spec",
                           evaluate(pg, {"kind": "count",
                                         "selector": "table tr",
                                         "equals": 5})[0]))

            # --- 6. url spec
            checks.append(("url spec",
                           evaluate(pg, {"kind": "url",
                                         "contains": "index.html"})[0]))
            b.close()
    finally:
        httpd.shutdown()

    failed = 0
    for name, ok in checks:
        print("[%s] %s" % ("PASS" if ok else "FAIL", name))
        failed += (0 if ok else 1)
    print("%s (%d checks)" % ("ALL PASS" if not failed else "FAILURES",
                              len(checks)))
    return failed == 0


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
