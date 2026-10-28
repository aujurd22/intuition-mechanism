# -*- coding: utf-8 -*-
"""P307b: controlled test - fly EMD vs raw frame difference on real UI pages.

Random clicks on MiniWoB pages mostly change nothing, so the first experiment
could not build ground truth.  Here the change is injected deterministically on
top of real pages, which gives exact boxes:

  cond "popup"  : a modal-ish panel appears at a known box   -> localization
  cond "static" : 400ms passes, nothing changes              -> false alarms
  cond "scroll" : the page content shifts by 240px           -> translation

For each condition and each detector (raw |dI|, Reichardt EMD) we report the
detected area fraction, precision/recall against the popup box, and latency.
A fly-like front-end is only worth it if it (a) localizes popups comparably and
(b) stays quiet under scroll/static where a raw diff explodes.
"""

import io
import json
import os
import sys
import time

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import p291_miniwob as M

W, H = 480, 360


def gray(png):
    return np.asarray(Image.open(io.BytesIO(png)).convert("L").resize((W, H)),
                      dtype=np.float32) / 255.0


def raw_diff(a, b, thr):
    return (np.abs(b - a) > thr).astype(np.float32)


def emd(a, b, thr):
    a_r = np.roll(a, 1, axis=1)
    b_r = np.roll(b, 1, axis=1)
    return (np.abs(a_r * b - a * b_r) > thr).astype(np.float32)


def box_mask(x, y, w, h, shape):
    m = np.zeros(shape, dtype=np.float32)
    sx, sy = shape[1] / 800.0, shape[0] / 600.0
    m[max(0, int(y * sy)):int((y + h) * sy),
      max(0, int(x * sx)):int((x + w) * sx)] = 1.0
    return m


def prf(det, gt):
    det = det > 0
    gt = gt > 0
    if not det.any():
        return 0.0, 0.0, 0.0
    inter = float((det & gt).sum())
    p = inter / float(det.sum())
    r = inter / float(gt.sum()) if gt.sum() else 0.0
    return p, r, 2 * p * r / (p + r + 1e-9)


POPUP_JS = """
() => {
  const d = document.createElement('div');
  d.id = 'fly-test-popup';
  d.style.cssText = 'position:fixed;left:220px;top:160px;width:320px;height:180px;' +
    'background:#f5f5f5;border:2px solid #333;border-radius:6px;z-index:9999;' +
    'box-shadow:0 6px 24px rgba(0,0,0,.35);';
  d.innerHTML = '<div style="padding:14px;font:16px sans-serif">Confirm action?' +
                '<div style="margin-top:60px"><button>Cancel</button> ' +
                '<button>OK</button></div></div>';
  document.body.appendChild(d);
  return {x:220,y:160,w:320,h:180};
}
"""

REMOVE_JS = """
() => { const e = document.getElementById('fly-test-popup'); if (e) e.remove(); }
"""


def collect(n_tasks=20):
    httpd = M.serve()
    from playwright.sync_api import sync_playwright
    eps = []
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True)
        pg = b.new_page(viewport={"width": 800, "height": 600})
        env = M.MiniWobEnv(pg)
        for task in M.TASKS[:n_tasks]:
            try:
                env.start(task)
            except Exception:
                continue
            pg.wait_for_timeout(200)
            # ---- static: nothing happens
            s0 = pg.screenshot()
            pg.wait_for_timeout(400)
            s1 = pg.screenshot()
            eps.append(("static", task, gray(s0), gray(s1), None))
            # ---- popup: exact GT box
            pg.evaluate(REMOVE_JS)
            pg.wait_for_timeout(120)
            s0 = pg.screenshot()
            gtb = pg.evaluate(POPUP_JS)
            pg.wait_for_timeout(250)
            s1 = pg.screenshot()
            pg.evaluate(REMOVE_JS)
            eps.append(("popup", task, gray(s0), gray(s1), gtb))
            # ---- scroll: content shifts (only if page is scrollable)
            pg.evaluate("window.scrollTo(0,0)")
            pg.wait_for_timeout(150)
            s0 = pg.screenshot()
            pg.evaluate("window.scrollBy(0, 240)")
            pg.wait_for_timeout(250)
            s1 = pg.screenshot()
            eps.append(("scroll", task, gray(s0), gray(s1), None))
        b.close()
    httpd.shutdown()
    return eps


def sweep(eps, fn, thrs, cond):
    best = None
    for t in thrs:
        ps, rs, fs, areas = [], [], [], []
        for c, task, g0, g1, gtb in eps:
            if c != cond:
                continue
            det = fn(g0, g1, t)
            areas.append(float(det.mean()))
            if cond == "popup" and gtb:
                gt = box_mask(gtb["x"], gtb["y"], gtb["w"], gtb["h"], g0.shape)
                p, r, f = prf(det, gt)
                ps.append(p); rs.append(r); fs.append(f)
        row = {"thr": t, "area": round(float(np.mean(areas)), 4),
               "precision": round(float(np.mean(ps)), 3) if ps else None,
               "recall": round(float(np.mean(rs)), 3) if rs else None,
               "f1": round(float(np.mean(fs)), 3) if fs else None}
        if best is None:
            best = row
        elif cond == "popup" and (best["f1"] or 0) < (row["f1"] or 0):
            best = row
        elif cond != "popup" and best["area"] > row["area"]:
            best = row
    return best


def main(n_tasks=20):
    eps = collect(n_tasks)
    n = {c: sum(1 for e in eps if e[0] == c) for c in ("static", "popup", "scroll")}
    print("episodes:", n)
    raw_thrs = [0.01, 0.02, 0.03, 0.05, 0.08, 0.12]
    emd_thrs = [0.0003, 0.0006, 0.001, 0.002, 0.004, 0.008]
    out = {}
    for cond in ("static", "popup", "scroll"):
        # for static/scroll we report the *quietest* threshold that still has
        # comparable popup recall, chosen on the popup slice
        out[cond] = {}
        for name, fn, thrs in (("raw", raw_diff, raw_thrs), ("emd", emd, emd_thrs)):
            out[cond][name] = sweep(eps, fn, thrs, cond)
    # popup: pick best f1 threshold, then report its static/scroll area
    for name, fn, thrs in (("raw", raw_diff, raw_thrs), ("emd", emd, emd_thrs)):
        best_pop = None
        for t in thrs:
            ps, rs, fs = [], [], []
            for c, task, g0, g1, gtb in eps:
                if c != "popup" or not gtb:
                    continue
                gt = box_mask(gtb["x"], gtb["y"], gtb["w"], gtb["h"], g0.shape)
                p, r, f = prf(fn(g0, g1, t), gt)
                ps.append(p); rs.append(r); fs.append(f)
            row = {"thr": t, "precision": round(float(np.mean(ps)), 3),
                   "recall": round(float(np.mean(rs)), 3),
                   "f1": round(float(np.mean(fs)), 3)}
            if best_pop is None or row["f1"] > best_pop["f1"]:
                best_pop = row
        t_best = best_pop["thr"]
        stat = float(np.mean([float(fn(e[2], e[3], t_best).mean())
                              for e in eps if e[0] == "static"]))
        scr = float(np.mean([float(fn(e[2], e[3], t_best).mean())
                             for e in eps if e[0] == "scroll"]))
        out[name] = {"best_popup": best_pop,
                     "static_area": round(stat, 4),
                     "scroll_area": round(scr, 4)}
    # latency
    lat = {}
    for name, fn in (("raw", raw_diff), ("emd", emd)):
        ts = []
        for c, task, g0, g1, gtb in eps[:30]:
            t0 = time.perf_counter()
            fn(g0, g1, 0.05 if name == "raw" else 0.001)
            ts.append((time.perf_counter() - t0) * 1000)
        lat[name] = round(float(np.mean(ts)), 2)
    out["latency_ms"] = lat
    json.dump(out, open("p307_flyvision2.json", "w"), ensure_ascii=False, indent=1)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return out


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 20)
