# -*- coding: utf-8 -*-
"""P309: OSWorld evaluator bridge.

OSWorld scores a task with a getter (read state from the VM) + a metric
(compare against expected). Re-implementing that library is a waste - it is
already in the repo and its dependencies (openpyxl/pandas/python-pptx/pymupdf/
skimage) are installed. What is missing is only a thin env/controller adapter,
which is what this module provides:

    GuestAdapter  - the handful of controller methods the getters call
                    (/file, /screen_size, /window_size, /desktop_path,
                     /list_directory, /wallpaper, /accessibility, /terminal)
    FakeEnv       - the attributes getters read off the env (controller, vm_ip)
    evaluate_task - the same getter/metric/conj logic as DesktopEnv.evaluate

Usage:
    python p305_osworld_eval.py <task-id> [...]
"""

import json
import os
import sys
import urllib.parse
import urllib.request

REPO = os.path.dirname(os.path.abspath(__file__))
OSW = os.path.join(REPO, "bench", "OSWorld")
if OSW not in sys.path:
    sys.path.insert(0, OSW)


_STUBBED = {}


def _ensure_stubs():
    """Stub heavy/unused optional deps so OSWorld's getter package imports.

    We never evaluate audio/ML tasks here; librosa/easyocr/torch pull hundreds of
    MB and break the import chain. Stubbing them is safe: if such a getter is
    actually called it will raise AttributeError and the task is reported as
    unsupported instead of crashing the run.
    """
    import types
    for name in ("librosa", "easyocr", "torch", "transformers", "ag2",
                 "docker", "skimage", "soundfile", "numba"):
        try:
            __import__(name)
            continue
        except Exception:
            pass
        mod = types.ModuleType(name)
        mod.__getattr__ = lambda attr, _n=name: (_ for _ in ()).throw(
            AttributeError("%s.%s is stubbed" % (_n, attr)))
        sys.modules[name] = mod
        _STUBBED[name] = True


class GuestAdapter:
    """Controller subset used by OSWorld getters (HTTP only, no DesktopEnv)."""

    def __init__(self, base="http://127.0.0.1:5000", timeout=180):
        self.base = base
        self.timeout = timeout
        self.vm_ip = "127.0.0.1"

    # ---- low level
    def _get(self, path, timeout=None):
        with urllib.request.urlopen(self.base + path,
                                    timeout=timeout or self.timeout) as r:
            return r.read()

    def _post(self, path, data=None, json_body=None, timeout=None):
        headers = {}
        body = None
        if json_body is not None:
            body = json.dumps(json_body).encode()
            headers["Content-Type"] = "application/json"
        elif data is not None:
            body = urllib.parse.urlencode(data).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        req = urllib.request.Request(self.base + path, data=body, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout or self.timeout) as r:
            return r.read()

    # ---- controller API used by getters
    def get_file(self, file_path, *, strict=False):
        raw = self._post("/file", data={"file_path": file_path})
        if not raw:
            if strict:
                raise FileNotFoundError(file_path)
            return None
        return raw

    def get_vm_screen_size(self):
        return json.loads(self._post("/screen_size"))

    def get_vm_window_size(self, app_class_name):
        return json.loads(self._post("/window_size",
                                     data={"app_class_name": app_class_name}))

    def get_vm_desktop_path(self):
        return self._post("/desktop_path").decode()

    def get_vm_directory_tree(self, path):
        return json.loads(self._post("/list_directory", json_body={"path": path}))

    def get_vm_wallpaper(self):
        return self._post("/wallpaper")

    def get_accessibility_tree(self):
        return self._get("/accessibility").decode()

    def get_terminal_output(self):
        return self._get("/terminal").decode()

    def execute_python_command(self, command):
        body = {"command": ["python", "-c", command], "shell": False}
        return json.loads(self._post("/execute", json_body=body))


class FakeEnv:
    """Minimal stand-in for DesktopEnv: getters only need controller + vm_ip."""

    def __init__(self, controller, instruction=""):
        self.controller = controller
        self.vm_ip = controller.vm_ip
        self.instruction = instruction
        self.action_history = []
        self.is_environment_used = True
        self.cache_dir = os.path.join(REPO, "bench", "osworld_cache")
        os.makedirs(self.cache_dir, exist_ok=True)
        self.vm_platform = "Ubuntu"
        # attributes some getters read directly off the env
        self.server_port = 5000
        self.chromium_port = 1337
        self.vlc_port = 8080
        self.current_use_proxy = False
        self.vm_machine = "virtualbox"
        self.setup_controller = None
        self.getters = None
        self.evaluators = None
        self.getter = None


def evaluate_task(env, task):
    """Replicates DesktopEnv.evaluate() without importing DesktopEnv."""
    _ensure_stubs()
    from desktop_env.evaluators import getters, metrics

    ev = task["evaluator"]
    ev_list = [ev] if isinstance(ev, dict) else list(ev)
    scores = []
    details = []
    for one in ev_list:
        func = one.get("func")
        if func == "infeasible":
            continue
        funcs = func if isinstance(func, list) else [func]
        res = one.get("result")
        res_list = res if isinstance(res, list) else [res]
        exp = one.get("expected")
        exp_list = exp if isinstance(exp, list) else ([exp] if exp else [None])
        opts = one.get("options", {})
        opts_list = opts if isinstance(opts, list) else [opts] * len(funcs)
        conj = one.get("conj", "and")

        part = []
        for i, fname in enumerate(funcs):
            metric_fn = getattr(metrics, fname, None)
            if metric_fn is None:
                details.append("no-metric:" + str(fname))
                continue
            rcfg = res_list[i] if i < len(res_list) else {}
            if not isinstance(rcfg, dict):
                rcfg = {}
            gfn = getattr(getters, "get_" + str(rcfg.get("type")), None)
            if gfn is None:
                details.append("no-getter:" + str(rcfg.get("type")))
                continue
            try:
                result_state = gfn(env, rcfg)
            except FileNotFoundError:
                part.append(0.0)
                continue
            except Exception as ex:
                details.append("getter-error:%s" % str(ex)[:60])
                part.append(0.0)
                continue

            expected_state = None
            if exp_list and i < len(exp_list) and exp_list[i]:
                ecfg = exp_list[i]
                efn = getattr(getters, "get_" + str(ecfg.get("type")), None)
                if efn:
                    try:
                        expected_state = efn(env, ecfg)
                    except Exception as ex:
                        details.append("expected-error:%s" % str(ex)[:40])
            opt = opts_list[i] if i < len(opts_list) else {}
            try:
                if expected_state is not None:
                    m = metric_fn(result_state, expected_state, **(opt or {}))
                else:
                    m = metric_fn(result_state, **(opt or {}))
            except Exception as ex:
                details.append("metric-error:%s" % str(ex)[:60])
                m = 0.0
            part.append(float(m))

        if part:
            scores.append(sum(part) / len(part) if conj == "and" else max(part))
            details.append(",".join("%s=%s" % (f, round(p, 2))
                                    for f, p in zip(funcs, part)))
    if not scores:
        return None, "; ".join(details)[:200]
    return sum(scores) / len(scores), "; ".join(details)[:200]


def main(task_ids):
    import p304_osworld as A
    vm = A.OSWorldVM()
    if not vm.wait_ready(60):
        print("VM not reachable")
        return 1
    ctrl = GuestAdapter()
    res = []
    for tid in task_ids:
        path = None
        for root, _, files in os.walk(os.path.join(OSW, "evaluation_examples", "examples")):
            if tid + ".json" in files:
                path = os.path.join(root, tid + ".json")
                break
        if not path:
            print("not found:", tid)
            continue
        task = json.load(open(path, encoding="utf-8"))
        if not vm.reset():
            print("reset failed:", tid)
            continue
        import p310_osworld_setup as S
        try:
            S.run_setup(vm, task, verbose=False)
        except Exception as ex:
            print("  setup error:", str(ex)[:80])
        rec = A.run_task(vm, task, max_steps=8)
        env = FakeEnv(ctrl, task.get("instruction", ""))
        score, detail = evaluate_task(env, task)
        res.append({"id": tid, "score": score, "detail": detail,
                    "wall_s": rec["wall_s"]})
        print("[%s] %s  %5.1fs  %s" % (
            "OK  " if score == 1 else ("??  " if score is None else "MISS"),
            tid[:8], rec["wall_s"], (task.get("instruction") or "")[:46]))
    ok = sum(1 for r in res if r["score"] == 1)
    scored = sum(1 for r in res if r["score"] is not None)
    print(json.dumps({"n": len(res), "solved": ok, "scored": scored,
                      "rate_all": round(ok / len(res), 3) if res else 0,
                      "rate_scored": round(ok / scored, 3) if scored else 0,
                      "results": res}, ensure_ascii=False)[:1500])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
