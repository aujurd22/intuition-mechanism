# -*- coding: utf-8 -*-
"""P304: OSWorld driver for the FastUse agent (no DesktopEnv, no vision).

The OSWorld VM exposes a tiny HTTP server (port 5000) with:
    GET  /screenshot   -> PNG
    GET  /accessibility-> AT-SPI XML
    POST /execute      -> {"command": [...], "shell": bool}

We drive it the same way we drive Windows: read a structured accessibility
tree (AT-SPI instead of DOM/UIA), decide in text, act with pyautogui by
coordinate.  That keeps the whole loop model-agnostic and cheap (no screenshots
in the prompt), which is the architecture difference that matters on desktop.

Responsibilities:
    OSWorldVM        - HTTP client, a11y walker, pyautogui actions
    reset()          - revert the VirtualBox snapshot so every task starts clean
    run_task()       - observation/action loop with a mechanical done-check
    evaluate()       - the subset of OSWorld evaluators we can run locally
"""

import json
import os
import re
import subprocess
import time
import urllib.request

VBOX = r"C:\Program Files\Oracle\VirtualBox\VBoxManage.exe"
VM_NAME = "OSWorld"
SNAPSHOT = "init"
BASE = "http://127.0.0.1:5000"

A11Y_WALK = r'''
import json, sys
try:
    import pyatspi
except Exception as e:
    print(json.dumps({"ok": False, "err": str(e)})); sys.exit(0)
d = pyatspi.Registry.getDesktop(0)
out = []
SKIP = {"filler", "panel", "scroll pane", "viewport", "separator", "redundant object"}
seen = set()
def walk(n, depth=0):
    if len(out) >= 60 or depth > 7:
        return
    try:
        role = n.getRoleName() or ""
        name = (n.name or "").strip()
    except Exception:
        return
    x = y = w = h = 0
    try:
        e = n.queryComponent().getExtents(pyatspi.DESKTOP_COORDS)
        x, y, w, h = e.x, e.y, e.width, e.height
    except Exception:
        pass
    ACT = ("push button", "entry", "menu item", "check box", "radio button",
           "combo box", "page tab", "link", "text", "menu", "spin button",
           "toggle button", "slider", "table cell", "list item", "frame")
    key = (role, name[:40])
    if (w > 4 and h > 4 and role not in SKIP and key not in seen
            and (name or role in ACT)):
        seen.add(key)
        out.append({"role": role, "name": name[:48], "depth": depth,
                    "x": int(x), "y": int(y), "w": int(w), "h": int(h)})
    try:
        nchild = n.childCount
    except Exception:
        return
    for i in range(nchild):
        walk(n.getChildAtIndex(i), depth + 1)
for i in range(d.childCount):
    walk(d.getChildAtIndex(i))
print(json.dumps({"ok": True, "nodes": out}, ensure_ascii=False))
'''


class OSWorldVM:
    def __init__(self, base=BASE, timeout=120):
        self.base = base
        self.timeout = timeout

    # ---------------- transport ----------------
    def _post(self, path, payload, timeout=None):
        req = urllib.request.Request(
            self.base + path, data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout or self.timeout) as r:
            return json.loads(r.read())

    def _get(self, path, timeout=None):
        with urllib.request.urlopen(self.base + path,
                                    timeout=timeout or self.timeout) as r:
            return r.read()

    def exec_py(self, code, timeout=None):
        """Run python inside the guest; returns stdout text."""
        out = self._post("/execute",
                         {"command": ["python", "-c", code], "shell": False},
                         timeout)
        return (out or {}).get("output", "")

    SUDO_PW = "password"

    def exec_sh(self, cmd, timeout=None, sudo=False):
        """Run a shell command in the guest.

        The guest user has passwordless-free sudo; commands that mention sudo
        are wrapped with `sudo -S` and the known password so they do not hang
        waiting for a TTY (a very common silent failure).
        """
        cmd = str(cmd or "")
        if sudo or "sudo " in cmd:
            clean = cmd.replace("sudo ", "")
            cmd = ("printf '%s\\n' '%s' | sudo -S bash -c %s"
                   % (self.SUDO_PW, self.SUDO_PW, json.dumps(clean)))
        out = self._post("/execute", {"command": cmd, "shell": True}, timeout)
        return (out or {}).get("output", "")

    def screenshot(self):
        return self._get("/screenshot")

    # ---------------- observation ----------------
    def nodes(self):
        out = self.exec_py(A11Y_WALK, timeout=180)
        try:
            data = json.loads(out.strip().splitlines()[-1])
        except Exception:
            return []
        return data.get("nodes", []) if data.get("ok") else []

    def windows(self):
        try:
            return [n["name"] for n in self.nodes() if n.get("role") == "frame"][:5]
        except Exception:
            return []

    def observe_text(self, cap=70):
        lines = []
        for i, n in enumerate(self.nodes()[:cap], 1):
            label = n["name"] or ""
            lines.append('[e%d] %s "%s" at(%d,%d) %dx%d'
                         % (i, n["role"], label, n["x"], n["y"], n["w"], n["h"]))
        return lines

    # ---------------- actions ----------------
    def click(self, x, y, double=False, right=False):
        btn = "right" if right else "left"
        clicks = 2 if double else 1
        self.exec_py("import pyautogui; pyautogui.click(%d, %d, clicks=%d, "
                     "button='%s')" % (x, y, clicks, btn))

    def type_text(self, text):
        payload = text.replace("\\", "\\\\").replace("'", "\\'")
        self.exec_py("import pyautogui; pyautogui.write('%s', interval=0.02)"
                     % payload)

    def key(self, combo):
        self.exec_py("import pyautogui; pyautogui.hotkey(*'%s'.split('+'))" % combo)

    def scroll(self, amount=3):
        self.exec_py("import pyautogui; pyautogui.scroll(%d)" % amount)

    # ---------------- lifecycle ----------------
    def reset(self, wait=25):
        subprocess.run([VBOX, "controlvm", VM_NAME, "poweroff"], capture_output=True)
        time.sleep(2)
        subprocess.run([VBOX, "snapshot", VM_NAME, "restore", SNAPSHOT], capture_output=True)
        subprocess.run([VBOX, "startvm", VM_NAME, "--type", "headless"], capture_output=True)
        deadline = time.time() + wait
        while time.time() < deadline:
            try:
                if len(self.screenshot()) > 1000:
                    time.sleep(4)
                    return True
            except Exception:
                pass
            time.sleep(2)
        return False

    def wait_ready(self, timeout=180):
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                self._get("/screenshot", timeout=10)
                return True
            except Exception:
                time.sleep(2)
        return False


# ---------------------------------------------------------------------------
# evaluators we can run locally (no DesktopEnv)
# ---------------------------------------------------------------------------

def _rule_check(output, rules):
    inc = rules.get("include") or []
    exc = rules.get("exclude") or []

    def norm(s):
        return re.sub(r"\s+", " ", str(s or "")).strip().lower()

    got = norm(output)
    if inc and not all(norm(i) in got for i in inc):
        return False
    if exc and any(norm(e) in got for e in exc):
        return False
    return True


def evaluate(vm, task):
    """Return (score, detail) for the evaluator subset we support."""
    evs = task.get("evaluator") or {}
    if isinstance(evs, list):
        scores = []
        details = []
        for sub in evs:
            sc, det = _evaluate_one(vm, dict(task, evaluator=sub))
            if sc is None:
                continue
            scores.append(sc)
            details.append("%s -> %s" % (sub.get("func"), sc))
        if not scores:
            return None, "unsupported evaluator list"
        return sum(scores) / len(scores), "; ".join(details)
    return _evaluate_one(vm, task)


def _evaluate_one(vm, task):
    ev = task.get("evaluator") or {}
    func = ev.get("func")
    exp = ev.get("expected") or {}
    rule = exp.get("rules") if isinstance(exp, dict) else {}
    res = ev.get("result") or {}
    if isinstance(res, list):
        res = res[0] if res else {}
    rtype = res.get("type")

    if rtype == "vm_command_line":
        out = vm.exec_sh(res.get("command", ""))
    elif rtype == "vm_command_output":
        out = vm.exec_sh(res.get("command", ""))
    elif rtype == "command_line":
        out = vm.exec_sh(res.get("command", ""))
    else:
        return None, "unsupported evaluator result type: %s" % rtype

    if func in ("check_include_exclude",):
        return (1.0 if _rule_check(out, rule) else 0.0), (out or "")[:200]
    if func == "exact_match":
        want = (ev.get("expected") or {}).get("value")
        return (1.0 if str(out).strip() == str(want).strip() else 0.0), (out or "")[:200]
    return None, "unsupported evaluator func: %s" % func


# ---------------------------------------------------------------------------
# agent loop
# ---------------------------------------------------------------------------

SYS = (
    "你是 Linux(Ubuntu) 桌面操作执行器。看到任务和可访问元素列表（AT-SPI），输出一个动作 JSON。\n"
    "文件/系统/命令行类任务优先用 shell 动作（例如 ls、cat、mkdir、chmod、ssh 配置），"
    "比点 GUI 稳；需要 GUI 时才点。\n"
    "格式：{\"action\":\"click|click_xy|double_click|right_click|type|key|scroll|done\","
    "\"ref\":\"eN\",\"x\":数字,\"y\":数字,\"text\":\"要输入的文字\",\"key\":\"ctrl+l\"}。\n"
    "规则：\n"
    "1. 一次只输出一个动作，不要解释；\n"
    "2. 元素列表里有对应元素时用 ref；只有坐标时用 click_xy；\n"
    "3. 打开网址：先用 ctrl+l 聚焦地址栏，再 type 网址，再 key Enter；\n"
    "4. 任务完成后用 done；\n"
    "5. 看不到目标时先滚动或换一个元素，不要重复同一个动作；\n"
    "6. shell 动作格式：{\"action\":\"shell\",\"cmd\":\"ls ~/Desktop\"}；\n"
    "7. 文件类任务用 shell 最稳：查看 cat、列目录 ls、追加一行 "
    "printf \"%s\\n\" \"内容\" >> 文件、替换 sed -i、压缩 unzip/tar；\n"
    "8. 进程类任务用 shell：pgrep -a <名字> 查、pkill -f <名字> 杀；\n"
    "9. 每次 shell 后看『上一步输出』，失败就换命令，不要原样重试。"
)


def llm(messages, model="doubao-seed-2.1-lite", timeout=60):
    key = _ark_key()
    url = "https://ark.cn-beijing.volces.com/api/plan/v3/chat/completions"
    body = {"model": model, "messages": messages, "max_tokens": 400,
            "temperature": 0.1, "thinking": {"type": "disabled"}}
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + key})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read())
    return (data["choices"][0]["message"].get("content") or "").strip()


def _ark_key():
    k = os.environ.get("ARK2_API_KEY", "")
    if k:
        return k
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env_plan")
    if os.path.exists(p):
        for ln in open(p, encoding="utf-8"):
            if ln.startswith("ARK2_API_KEY="):
                return ln.split("=", 1)[1].strip()
    return ""


APP_LAUNCH = {
    "chrome": "google-chrome --no-first-run --no-default-browser-check &",
    "writer": "libreoffice --writer &",
    "calc": "libreoffice --calc &",
    "impress": "libreoffice --impress &",
    "libreoffice": "libreoffice &",
    "gimp": "gimp &",
    "terminal": "gnome-terminal &",
    "files": "nautilus ~ &",
    "vscode": "code &",
    "vlc": "vlc &",
    "thunderbird": "thunderbird &",
}

PLAN_SYS = (
    "你是任务解析器。把 Linux 桌面任务解析成严格的 JSON，不要解释：\n"
    '{"app":"chrome|writer|calc|impress|libreoffice|gimp|terminal|files|vscode|vlc|thunderbird|unknown",'
    '"need_launch":true/false,"targets":["涉及的文件或路径"],"goal":"一句话最终状态"}'
)


def parse_task(task, model="doubao-seed-2.1-lite"):
    """Cheap one-shot plan: which app, must it be launched, what is the goal."""
    try:
        out = llm([{"role": "system", "content": PLAN_SYS},
                   {"role": "user", "content": task.get("instruction", "")}],
                  model=model)
        obj = parse_action(out) or {}
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}


def ensure_app(vm, plan, timeout=40):
    """Launch the task's application if it is not already running."""
    app = (plan or {}).get("app", "unknown")
    cmd = APP_LAUNCH.get(app)
    if not cmd:
        return "no-launch:" + str(app)
    probe = {"writer": "soffice.bin", "calc": "soffice.bin", "impress": "soffice.bin",
             "libreoffice": "soffice.bin", "chrome": "chrome", "gimp": "gimp",
             "terminal": "gnome-terminal", "files": "nautilus", "vscode": "code",
             "vlc": "vlc", "thunderbird": "thunderbird"}.get(app, app)
    out = vm.exec_sh("pgrep -f %s >/dev/null && echo RUNNING || echo STOPPED" % probe)
    if "RUNNING" in str(out):
        return "already-running:" + app
    vm.exec_sh("nohup %s >/dev/null 2>&1 &" % cmd)
    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(2)
        out2 = vm.exec_sh("pgrep -f %s >/dev/null && echo RUNNING || echo STOPPED" % probe)
        if "RUNNING" in str(out2):
            time.sleep(3)
            return "launched:" + app
    return "launch-timeout:" + app


def parse_action(text):
    i = text.find("{")
    if i < 0:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(text[i:])
    except Exception:
        return None
    return obj if isinstance(obj, dict) else None


def run_task(vm, task, max_steps=8, timeout_s=120):
    """Observe -> decide -> act until done or budget exhausted."""
    t0 = time.time()
    trace = []
    nodes = []
    feedback = ""
    plan = task.get("_plan")
    if plan is None:
        plan = parse_task(task)
        task["_plan"] = plan
    launch = ensure_app(vm, plan)
    trace.append(launch)
    for step in range(max_steps):
        if time.time() - t0 > timeout_s:
            trace.append({"step": step, "stop": "timeout"})
            break
        nodes = vm.nodes()
        state = []
        for i, n in enumerate(nodes[:70], 1):
            state.append('[e%d] %s "%s" at(%d,%d) %dx%d'
                         % (i, n["role"], n["name"], n["x"], n["y"], n["w"], n["h"]))
        wins = vm.windows()
        user = ("任务：%s\n计划：应用=%s 目标=%s\n\n当前窗口：%s\n\n上一步输出：%s\n\n可访问元素：\n%s\n\n已执行：%s\n输出下一个动作 JSON。"
                % (task.get("instruction", ""), plan.get("app", "?"),
                   plan.get("goal", "")[:60],
                   ", ".join(wins[:3]) or "(none)",
                   (feedback or "(none)")[:400],
                   "\n".join(state),
                   "; ".join(str(t) for t in trace[-4:]) if trace else ""))
        try:
            out = llm([{"role": "system", "content": SYS},
                       {"role": "user", "content": user}])
        except Exception as ex:
            trace.append("llm-error: %s" % str(ex)[:60])
            break
        act = parse_action(out)
        if not act:
            trace.append("unparseable: %s" % out[:40])
            break
        kind = act.get("action")
        ref = act.get("ref")
        target = None
        if ref and ref.startswith("e"):
            try:
                target = nodes[int(ref[1:]) - 1]
            except Exception:
                target = None
        try:
            if kind in ("click", "double_click", "right_click"):
                if target:
                    x = target["x"] + target["w"] // 2
                    y = target["y"] + target["h"] // 2
                else:
                    x, y = int(act.get("x", 0)), int(act.get("y", 0))
                if x <= 0 or y <= 0:
                    trace.append("click:no-coords")
                    continue
                vm.click(x, y, double=(kind == "double_click"),
                         right=(kind == "right_click"))
                trace.append("click(%d,%d)" % (x, y))
            elif kind == "click_xy":
                vm.click(int(act["x"]), int(act["y"]))
                trace.append("click_xy(%s,%s)" % (act["x"], act["y"]))
            elif kind == "type":
                vm.type_text(act.get("text", ""))
                trace.append("type(%r)" % act.get("text", "")[:20])
            elif kind == "key":
                vm.key(act.get("key", "Enter"))
                trace.append("key(%s)" % act.get("key"))
            elif kind == "shell":
                out_s = vm.exec_sh(act.get("cmd", ""), timeout=60)
                feedback = "shell> " + str(act.get("cmd", ""))[:80] + "\n" + str(out_s)[:400]
                trace.append("shell(%s)" % act.get("cmd", "")[:30])
            elif kind == "scroll":
                vm.scroll(int(act.get("amount", 3)))
                trace.append("scroll")
            elif kind == "done":
                trace.append("done")
                break
            else:
                trace.append("unknown:%s" % kind)
        except Exception as ex:
            trace.append("act-error: %s" % str(ex)[:60])
        time.sleep(0.4)
    return {"trace": trace, "wall_s": round(time.time() - t0, 1)}


def load_task(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main(task_ids, examples_dir, max_steps=8):
    vm = OSWorldVM()
    if not vm.wait_ready(60):
        print("VM not reachable")
        return
    results = []
    for tid in task_ids:
        path = None
        for root, _, files in os.walk(examples_dir):
            if tid + ".json" in files:
                path = os.path.join(root, tid + ".json")
                break
        if not path:
            print("task not found:", tid)
            continue
        task = load_task(path)
        if not vm.reset():
            print("reset failed for", tid)
            continue
        rec = run_task(vm, task, max_steps=max_steps)
        score, detail = evaluate(vm, task)
        rec.update({"id": tid, "instruction": task.get("instruction", "")[:60],
                    "score": score, "detail": detail})
        results.append(rec)
        print("[%s] %s  %.1fs  %s" % (
            "OK " if score else ("?? " if score is None else "MISS"),
            tid[:8], rec["wall_s"], rec["instruction"][:40]))
    ok = sum(1 for r in results if r["score"])
    print(json.dumps({"tasks": len(results), "solved": ok,
                      "rate": round(ok / len(results), 3) if results else 0,
                      "results": results}, ensure_ascii=False)[:2000])


if __name__ == "__main__":
    import sys
    ids = sys.argv[1:] or ["030eeff7-b492-4218-b312-701ec99ee0cc"]
    main(ids, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "bench", "OSWorld", "evaluation_examples", "examples"))
