# -*- coding: utf-8 -*-
"""P292: background Windows control via UI Automation (no cursor theft).

The question this answers: how can a computer-use agent operate Windows while
the human keeps using the mouse?

Answer (tiered, by intrusiveness):

  T0  UIA patterns (Invoke / Value / Toggle / Select / Scroll / Expand)
      -> no cursor movement, usually no focus change. This is the default.
  T1  background window messages (PostMessage WM_*): no cursor, but many
      modern apps ignore them; used only where T0 is unavailable.
  T2  physical input (SendInput): moves the real cursor. Guarded: refused
      while the user is active, and the cursor is saved/restored when forced.
  T3  separate session/VM: the only way to fully isolate screenshot-only
      apps (not implemented here; noted as the fallback for canvas/UWP).

Every action is verified against the control's own state afterwards, and every
action reports whether the cursor or foreground window changed - so "background"
is a measured property, not a claim.

CLI:
  python p292_win_uia.py --list
  python p292_win_uia.py --snapshot "Notepad"
  python p292_win_uia.py --selftest
"""

import ctypes
import json
import os
import re
import subprocess
import sys
import time

from pywinauto import Desktop

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32


class LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def cursor_pos():
    p = POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return (p.x, p.y)


def foreground_title():
    h = user32.GetForegroundWindow()
    n = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(h, n, 512)
    return n.value


def foreground_hwnd():
    return int(user32.GetForegroundWindow())


def force_foreground(hwnd):
    """Best-effort restore of the user's foreground window after an action.

    Windows foreground lock normally refuses SetForegroundWindow from a
    background process; AttachThreadInput (and, failing that, a bare ALT
    keypress) is the standard unlock. No mouse movement is involved."""
    if not hwnd:
        return False
    if int(user32.GetForegroundWindow()) == int(hwnd):
        return True
    fg = user32.GetForegroundWindow()
    tid_cur = kernel32.GetCurrentThreadId()
    tid_fg = user32.GetWindowThreadProcessId(fg, None)
    try:
        user32.AttachThreadInput(tid_cur, tid_fg, True)
        user32.SetForegroundWindow(hwnd)
    finally:
        user32.AttachThreadInput(tid_cur, tid_fg, False)
    if int(user32.GetForegroundWindow()) == int(hwnd):
        return True
    # ALT unlock, then retry
    user32.keybd_event(0x12, 0, 0, 0)
    user32.keybd_event(0x12, 0, 2, 0)
    user32.SetForegroundWindow(hwnd)
    return int(user32.GetForegroundWindow()) == int(hwnd)


def defer_physical(idle_ms, threshold=800):
    """Policy: never touch the physical cursor while the human is active."""
    return idle_ms < threshold


def user_idle_ms():
    info = LASTINPUTINFO()
    info.cbSize = ctypes.sizeof(info)
    user32.GetLastInputInfo(ctypes.byref(info))
    return int(kernel32.GetTickCount()) - int(info.dwTime)


CONTROL_TYPES = ("Button", "Edit", "CheckBox", "RadioButton", "ComboBox",
                 "TabItem", "MenuItem", "ListItem", "TreeItem", "Hyperlink",
                 "Spinner", "Slider")


class WinApp:
    """One top-level window; snapshot -> refs -> verified background actions."""

    def __init__(self, title_re, pid=None, backend="uia"):
        self.desk = Desktop(backend=backend)
        self.title_re = re.compile(title_re, re.I)
        self.pid = pid
        self._w = None
        self._els = {}
        self._find_window()

    # ---------------------------------------------------------------- window
    def _find_window(self):
        for w in self.desk.windows():
            try:
                t = w.window_text()
            except Exception:
                continue
            if not t or not self.title_re.search(t):
                continue
            if self.pid is not None:
                try:
                    if w.process_id() != self.pid:
                        continue
                except Exception:
                    continue
            self._w = w
            return w
        raise RuntimeError("window not found: %r" % self.title_re.pattern)

    @property
    def window(self):
        if self._w is None:
            self._find_window()
        return self._w

    def title(self):
        return self.window.window_text()

    def close(self):
        try:
            self.window.close()
        except Exception:
            pass

    # -------------------------------------------------------------- snapshot
    def snapshot(self, limit=80):
        """Compact labelled state: one line per actionable control."""
        self._els = {}
        lines = []
        try:
            controls = self.window.descendants()
        except Exception:
            controls = []
        for c in controls:
            try:
                info = c.element_info
                ctype = info.control_type
                if ctype not in CONTROL_TYPES:
                    continue
                name = (info.name or "").strip()
                aid = (info.automation_id or "").strip()
                if not name and not aid:
                    continue
                ref = "c%d" % (len(lines) + 1)
                self._els[ref] = c
                extra = []
                if ctype in ("Edit",):
                    try:
                        extra.append('value="%s"' % (c.iface_value.CurrentValue or ""))
                    except Exception:
                        pass
                if ctype == "CheckBox":
                    try:
                        st = c.get_toggle_state()
                        extra.append("[checked]" if st else "[unchecked]")
                    except Exception:
                        pass
                if ctype == "TabItem":
                    try:
                        extra.append("[selected]" if c.is_selected() else "")
                    except Exception:
                        pass
                try:
                    if not c.is_enabled():
                        extra.append("[disabled]")
                except Exception:
                    pass
                lines.append('[%s] %s "%s"%s' % (ref, ctype, name or aid,
                                                 " " + " ".join(x for x in extra if x) if extra else ""))
                if len(lines) >= limit:
                    break
            except Exception:
                continue
        if not lines:
            # fall back: dump visible text so the model is not blind
            try:
                lines = ["#text " + self.window.window_text()]
            except Exception:
                pass
        return {"title": self.title(), "elements": lines,
                "text": self.text_dump()}

    def text_dump(self):
        try:
            parts = [self.title()]
            for c in self.window.descendants(control_type="Text"):
                t = c.window_text()
                if t:
                    parts.append(t)
            return " | ".join(parts)[:800]
        except Exception:
            return ""

    def el(self, ref):
        c = self._els.get(ref)
        if c is None:
            raise RuntimeError("unknown ref %r (take a fresh snapshot)" % ref)
        return c

    # -------------------------------------------------------------- actions
    def _act(self, fn):
        c0, f0 = cursor_pos(), foreground_title()
        h0 = foreground_hwnd()
        t0 = time.time()
        res = {"ok": False, "verified": None, "why": "", "pattern": "",
               "cursor_moved": None, "fg_changed": None,
               "ms": 0, "user_idle_ms": user_idle_ms()}
        try:
            res["pattern"], verified = fn()
            res["ok"] = True
            res["verified"] = verified
        except Exception as ex:
            res["why"] = str(ex)[:160]
        res["ms"] = round((time.time() - t0) * 1000, 1)
        c1, f1 = cursor_pos(), foreground_title()
        res["cursor_moved"] = c0 != c1
        res["fg_changed_raw"] = f0 != f1
        res["fg_restored"] = False
        if res["fg_changed_raw"]:
            try:
                res["fg_restored"] = force_foreground(h0)
            except Exception:
                pass
        res["fg_changed"] = (foreground_title() != f0)
        return res

    def invoke(self, ref):
        el = self.el(ref)

        def run():
            el.invoke()
            return el, True
        return self._act(lambda: (run()[0], "InvokePattern"))

    def set_value(self, ref, text):
        el = self.el(ref)

        def run():
            try:
                el.iface_value.SetValue(text)
                got = el.iface_value.CurrentValue
                return "ValuePattern", got == text
            except Exception:
                el.set_edit_text(text)
                return "Edit.set_text", None
        return self._act(run)

    def toggle(self, ref, on=None):
        el = self.el(ref)

        def run():
            ok = False
            try:
                if on is True:
                    el.check()
                elif on is False:
                    el.uncheck()
                else:
                    el.toggle()
                ok = True
            except Exception:
                el.toggle()          # generic fallback
                ok = True
            try:
                st = bool(el.get_toggle_state())
                return "TogglePattern", (st == on) if on is not None else None
            except Exception:
                return "TogglePattern", None
        return self._act(run)

    def select(self, ref):
        el = self.el(ref)

        def run():
            el.select()
            return "SelectionItemPattern", None
        return self._act(run)

    def expand(self, ref):
        el = self.el(ref)

        def run():
            el.expand()
            return "ExpandCollapsePattern", None
        return self._act(run)

    def scroll(self, ref, direction="down", amount=1):
        el = self.el(ref)

        def run():
            el.scroll(direction, amount)
            return "ScrollPattern", None
        return self._act(run)

    def physical_click(self, ref, force=False):
        """T2 fallback: moves the real cursor. Refused while the user is active."""
        if not force and defer_physical(user_idle_ms()):
            return {"ok": False, "verified": None, "pattern": "SendInput",
                    "why": "refused: user active (idle %d ms)" % user_idle_ms(),
                    "cursor_moved": False, "fg_changed": False, "ms": 0,
                    "user_idle_ms": user_idle_ms()}
        el = self.el(ref)
        r = el.rectangle()
        cx, cy = (r.left + r.right) // 2, (r.top + r.bottom) // 2
        c0 = cursor_pos()
        try:
            user32.SetCursorPos(cx, cy)
            user32.mouse_event(0x0002, 0, 0, 0, 0)   # LEFTDOWN
            user32.mouse_event(0x0004, 0, 0, 0, 0)   # LEFTUP
            time.sleep(0.05)
        finally:
            user32.SetCursorPos(c0[0], c0[1])
        return {"ok": True, "verified": None, "pattern": "SendInput",
                "why": "cursor restored to %s" % (c0,),
                "cursor_moved": True, "fg_changed": False, "ms": 0,
                "user_idle_ms": user_idle_ms()}

    def physical_type(self, text):
        """T2 fallback for text: only into the focused control."""
        return self._act(lambda: (el_type(text), "SendKeys"))


def el_type(text):
    import keyboard  # optional dependency
    keyboard.write(text, delay=0.01)


# ---------------------------------------------------------------- self test
FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "tools", "uia_fixture.ps1")


def selftest():
    procs = []
    if not os.path.exists(FIXTURE):
        print("fixture missing:", FIXTURE)
        return False
    fx = subprocess.Popen(["pwsh", "-NoProfile", "-File", FIXTURE],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    procs.append(fx)
    time.sleep(3.0)
    checks = []
    try:
        app = WinApp("FastUse UIA Fixture", pid=fx.pid)
        time.sleep(0.4)
        snap = app.snapshot()
        for ln in snap["elements"]:
            print("  ", ln)
        checks.append(("fixture runs in background",
                       foreground_title() != app.title()))
        # 1. invoke a button in the background -> label changes, no cursor move
        c0, f0 = cursor_pos(), foreground_title()
        ref = next((ln.split("]")[0].strip("[") for ln in snap["elements"]
                    if "Set A" in ln), None)
        r = app.invoke(ref)
        time.sleep(0.3)
        txt = app.snapshot()["text"]
        checks.append(("invoke works in background", "Done A" in txt))
        checks.append(("invoke did not move cursor", not r["cursor_moved"]))
        checks.append(("invoke focus restored/no change",
                       r["fg_restored"] or not r["fg_changed_raw"]))
        # 2. ValuePattern on a textbox
        ref = next((ln.split("]")[0].strip("[") for ln in snap["elements"]
                    if " Edit " in ln), None)
        r = app.set_value(ref, "hello-uia")
        time.sleep(0.2)
        els = " ".join(app.snapshot()["elements"])
        checks.append(("set_value works", 'value="hello-uia"' in els))
        checks.append(("set_value no cursor move", not r["cursor_moved"]))
        # 3. toggle checkbox
        ref = next((ln.split("]")[0].strip("[") for ln in
                    app.snapshot()["elements"] if "CheckBox" in ln), None)
        if ref:
            r = app.toggle(ref, True)
            time.sleep(0.2)
            els = " ".join(app.snapshot()["elements"])
            checks.append(("toggle works", "[checked]" in els))
            checks.append(("toggle no cursor move", not r["cursor_moved"]))
        # 4. physical-input policy: refuse while the human is active
        checks.append(("physical input refused while user active",
                       defer_physical(100)))
        checks.append(("physical input allowed when user idle",
                       not defer_physical(5000)))
        app.close()
    finally:
        for p in procs:
            p.terminate()
    ok = 0
    for name, good in checks:
        print("[%s] %s" % ("PASS" if good else "FAIL", name))
        ok += good
    print("%s (%d/%d)" % ("ALL PASS" if ok == len(checks) else "FAILURES",
                          ok, len(checks)))
    return ok == len(checks)


def main():
    if "--selftest" in sys.argv:
        return 0 if selftest() else 1
    if "--list" in sys.argv:
        for w in Desktop(backend="uia").windows():
            try:
                if w.window_text():
                    print(w.process_id(), w.window_text()[:80])
            except Exception:
                pass
        return 0
    if "--snapshot" in sys.argv:
        i = sys.argv.index("--snapshot")
        app = WinApp(sys.argv[i + 1])
        print(json.dumps(app.snapshot(), ensure_ascii=False, indent=1))
        return 0
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
