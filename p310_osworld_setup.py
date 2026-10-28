# -*- coding: utf-8 -*-
"""P310: OSWorld task setup (the phase between reset and acting).

OSWorld's reset(config) does three things: revert the VM, place/copy files and
launch the applications the task needs, then open the initial state. Without
this phase every evaluator looks at a clean desktop and returns 0 no matter what
the agent did (e.g. compare_table asked for ~/Desktop/researchers.xlsx, which
had never been downloaded).

This module implements the config types by frequency of use in the benchmark:

    launch              (275)  run the app command in the background
    download            (278)  fetch files into the VM
    execute/command     (184)  run a shell command (with sudo password injected)
    open                (155)  xdg-open a path in the VM
    activate_window      (65)  wmctrl -a <name>
    chrome_open_tabs     (53)  open URLs in Chrome
    chrome_close_tabs     (1)  close a tab by URL
    sleep / python / desktop / other   best-effort

The guest password is injected for the {CLIENT_PASSWORD} placeholder OSWorld
uses, and sudo is routed through `sudo -S` so commands never hang on a TTY.
"""

import functools
import http.server
import json
import os
import shutil
import threading
import time
import urllib.request

CLIENT_PASSWORD = "password"


def _sh_quote(s):
    return "'" + str(s).replace("'", "'\\''") + "'"


HOST_SHARE_PORT = 8765
_SHARE = {"dir": None}


def _share_dir():
    """A host directory served to the guest over the NAT gateway (10.0.2.2)."""
    if _SHARE["dir"]:
        return _SHARE["dir"]
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                     "bench", "osworld_assets")
    os.makedirs(d, exist_ok=True)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=d)
    srv = http.server.ThreadingHTTPServer(("0.0.0.0", HOST_SHARE_PORT), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    _SHARE["dir"] = d
    return d


def host_fetch(url, timeout=180):
    """Download on the host (which has working network/proxy), return local path."""
    d = _share_dir()
    name = os.path.basename(url.split("?")[0]) or "asset.bin"
    local = os.path.join(d, name)
    if os.path.exists(local) and os.path.getsize(local) > 0:
        return local
    opener = urllib.request.build_opener()
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
    if proxy:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    with opener.open(url, timeout=timeout) as r, open(local, "wb") as f:
        shutil.copyfileobj(r, f)
    return local


def push_file(vm, local_path, dest, chunk=48000):
    """Copy a host file into the guest using only /execute (base64 chunks).

    The guest has no outbound internet and inbound traffic to the host is
    blocked by the Windows firewall, so /execute is the one channel that always
    works.
    """
    import base64
    data = open(local_path, "rb").read()
    b64 = base64.b64encode(data).decode()
    vm.exec_sh("rm -f /tmp/_up.b64", timeout=30)
    for i in range(0, len(b64), chunk):
        piece = b64[i:i + chunk]
        vm.exec_sh("printf %s >> /tmp/_up.b64" % json.dumps(piece), timeout=60)
    vm.exec_sh("mkdir -p %s" % _sh_quote(os.path.dirname(dest) or "/tmp"),
               timeout=30)
    vm.exec_sh("base64 -d /tmp/_up.b64 > %s && rm -f /tmp/_up.b64"
               % _sh_quote(dest), timeout=60)
    size = str(vm.exec_sh("stat -c %%s %s 2>/dev/null" % _sh_quote(dest),
                          timeout=20)).strip()
    return size.isdigit() and int(size) == len(data)


class SetupRunner:
    def __init__(self, vm, verbose=True):
        self.vm = vm
        self.verbose = verbose
        self.log = []

    # ------------------------------------------------------------------ utils
    def sh(self, cmd, timeout=180):
        cmd = str(cmd).replace("{CLIENT_PASSWORD}", CLIENT_PASSWORD)
        if "sudo" in cmd and "sudo -S" not in cmd:
            cmd = cmd.replace("sudo ", "sudo -S ")
            cmd = "printf '%s\\n' '%s' | " % (CLIENT_PASSWORD, CLIENT_PASSWORD) + cmd
        return self.vm.exec_sh(cmd, timeout=timeout)

    def _note(self, kind, ok, extra=""):
        self.log.append({"type": kind, "ok": ok, "extra": extra[:200]})
        if self.verbose:
            print("  setup[%s] %s %s" % (kind, "ok" if ok else "FAIL", extra[:80]))

    # ------------------------------------------------------------------ types
    def launch(self, p):
        cmd = p.get("command")
        if isinstance(cmd, list):
            cmd = " ".join(_sh_quote(c) if " " in str(c) else str(c) for c in cmd)
        self.sh("nohup %s >/dev/null 2>&1 &" % cmd, timeout=30)
        time.sleep(1.0)
        low = str(cmd).lower()
        if "chrome" in low:
            # the debug port is the readiness signal every later step depends on
            for _ in range(20):
                code = str(self.sh("curl -s -m 2 -o /dev/null -w '%{http_code}' "
                                   "http://localhost:1337/json/version",
                                   timeout=10)).strip()
                if code == "200":
                    break
                time.sleep(1.0)
        self._note("launch", True, cmd)

    def execute(self, p):
        cmd = p.get("command")
        if isinstance(cmd, list):
            cmd = " ".join(str(c) for c in cmd)
        out = self.sh(cmd)
        self._note("execute", True, str(out)[:80])

    def open_path(self, p):
        self.sh("xdg-open %s >/dev/null 2>&1 &" % _sh_quote(p.get("path", "")))
        time.sleep(0.6)
        self._note("open", True, p.get("path", ""))

    def download(self, p):
        """Fetch on the host, publish over NAT (guest has no direct internet)."""
        files = p.get("files") or []
        root = p.get("path") or "/home/user/Desktop"
        ok = True
        for f in files:
            url = f.get("url")
            if not url:
                ok = False
                continue
            dest = f.get("path") or os.path.join(
                root, os.path.basename(url.split("?")[0]))
            d = os.path.dirname(dest) or "/home/user"
            self.sh("mkdir -p %s" % _sh_quote(d), timeout=30)
            try:
                local = host_fetch(url)
            except Exception as ex:
                ok = False
                self._note("host-fetch", False, "%s %s" % (url[-40:], ex))
                continue
            try:
                pushed = push_file(self.vm, local, dest)
            except Exception as ex:
                pushed = False
                self._note("push", False, str(ex)[:80])
            if not pushed:
                ok = False
            if str(dest).endswith(".zip"):
                self.sh("cd %s && unzip -o %s >/dev/null 2>&1"
                        % (_sh_quote(d), _sh_quote(dest)), timeout=90)
        self._note("download", ok, str([f.get("url", "")[-40:] for f in files])[:120])

    def chrome_open_tabs(self, p):
        urls = p.get("urls_to_open") or []
        for u in urls:
            self.sh("google-chrome --new-window %s >/dev/null 2>&1 &" % _sh_quote(u))
            time.sleep(0.5)
        self._note("chrome_open_tabs", True, str(urls)[:100])

    def chrome_close_tabs(self, p):
        urls = p.get("urls_to_close") or []
        for u in urls:
            self.sh("pkill -f -- %s || true" % _sh_quote(u))   # crude but safe
        self._note("chrome_close_tabs", True, str(urls)[:100])

    def activate_window(self, p):
        name = p.get("window_name", "")
        out = self.sh("wmctrl -a %s 2>/dev/null || true" % _sh_quote(name))
        time.sleep(0.4)
        self._note("activate_window", True, name)

    # ------------------------------------------------------------- dispatcher
    def run(self, task):
        cfg = task.get("config") or []
        for item in cfg:
            kind = item.get("type")
            p = item.get("parameters") or {}
            try:
                if kind == "launch":
                    self.launch(p)
                elif kind in ("execute", "command"):
                    self.execute(p)
                elif kind == "execute_with_verification":
                    self.execute(p)
                elif kind == "open":
                    self.open_path(p)
                elif kind == "download":
                    self.download(p)
                elif kind == "chrome_open_tabs":
                    self.chrome_open_tabs(p)
                elif kind == "chrome_close_tabs":
                    self.chrome_close_tabs(p)
                elif kind == "activate_window":
                    self.activate_window(p)
                elif kind == "sleep":
                    time.sleep(float(p.get("time", 1)))
                elif kind == "python":
                    self.vm.exec_py(p.get("code", "pass"))
                elif kind in ("wallpaper", "desktop", "accessibility_tree",
                              "googledrive", "login", "update_browse_history",
                              "host_reference_date"):
                    self._note(kind, None, "skipped")
                else:
                    self._note(kind or "?", None, "unknown type")
            except Exception as ex:
                self._note(kind, False, "%s: %s" % (type(ex).__name__, ex))
        return self.log


def run_setup(vm, task, verbose=True):
    return SetupRunner(vm, verbose=verbose).run(task)


if __name__ == "__main__":
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import p304_osworld as A
    vm = A.OSWorldVM()
    task_id = sys.argv[1]
    path = None
    for root, _, files in os.walk(os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "bench", "OSWorld", "evaluation_examples", "examples")):
        if task_id + ".json" in files:
            path = os.path.join(root, task_id + ".json")
            break
    task = json.load(open(path, encoding="utf-8"))
    print("instruction:", task.get("instruction"))
    run_setup(vm, task)
    print(json.dumps(run_setup(vm, task), indent=1)[:600])
