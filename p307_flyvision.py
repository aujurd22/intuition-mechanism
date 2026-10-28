# -*- coding: utf-8 -*-
"""P307: is a fly-inspired motion front-end worth it for FastUse?

Hypothesis under test
---------------------
Raw frame-difference (what a screenshot agent would use to notice "something
happened") is fragile: any global shift (scroll, cursor, video) lights up the
whole frame.  The Hassenstein-Reichardt elementary motion detector (EMD) - the
circuit the fly uses in T4/T5 - is a *local, direction-selective* correlator, so
in principle it should ignore uniform translation and fire only where content
actually changed.

What we measure
---------------
1. localization: over real MiniWoB pages, do an action, then compare
     raw diff | d/dt | > thr
   against
     Reichardt correlator (two-quadrant, one-frame delay)
   on whether the detected region covers the DOM ground-truth change box, and
   how much of the detected area is false positive (outside GT).
2. translation robustness: scroll the page (everything moves) and measure the
   detected area fraction - raw diff should be ~1.0, EMD should stay low.
3. cost: frame-pair latency, and how many tokens a structured event map needs
   versus a ~1100-token screenshot in a VLM.

Everything runs on real pages from the MiniWoB++ checkout, so the numbers are
not synthetic.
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

W, H = 480, 360          # analysis resolution (fly-like coarse sampling)


# ---------------------------------------------------------------- encoding
def gray(png_bytes, size=(W, H)):
    img = Image.open(io.BytesIO(png_bytes)).convert("L").resize(size)
    return np.asarray(img, dtype=np.float32) / 255.0


def raw_diff(a, b, thr=0.12):
    return (np.abs(b - a) > thr).astype(np.float32)


def emd(a, b, thr=0.004):
    """Two-quadrant Hassenstein-Reichardt correlator.

    r = sum over neighbours of  H(t-1, x+dx) * H(t, x) - H(t-1, x) * H(t, x+dx)
    Positive lobe = motion in one direction; we keep the rectified magnitude,
    which is what T4/T5 relay to the lobula plate.
    """
    a_r = np.roll(a, 1, axis=1)
    b_r = np.roll(b, 1, axis=1)
    r = a_r * b - a * b_r
    return (np.abs(r) > thr).astype(np.float32)


# ---------------------------------------------------------------- metrics
def dilate(m, k=6):
    out = m.copy()
    for dy in range(-k, k + 1, 3):
        for dx in range(-k, k + 1, 3):
            out = np.maximum(out, np.roll(np.roll(m, dy, axis=0), dx, axis=1))
    return out


def box_mask(boxes, shape):
    m = np.zeros(shape, dtype=np.float32)
    h, w = shape
    sx = w / 800.0
    sy = h / 600.0
    for b in boxes:
        x0 = max(0, int(b["x"] * sx))
        y0 = max(0, int(b["y"] * sy))
        x1 = min(w, int((b["x"] + b["w"]) * sx))
        y1 = min(h, int((b["y"] + b["h"]) * sy))
        if x1 > x0 and y1 > y0:
            m[y0:y1, x0:x1] = 1.0
    return m


def score(det, gt):
    """(hit, precision, recall) for a binary detection map against GT boxes."""
    det = det > 0
    gt = gt > 0
    if not det.any():
        return 0, 0.0, 0.0
    inter = float((det & gt).sum())
    hit = 1 if inter > 0 else 0
    prec = inter / float(det.sum()) if det.sum() else 0.0
    rec = inter / float(gt.sum()) if gt.sum() else 0.0
    return hit, prec, rec


ELEMS_JS = """
() => Array.from(document.querySelectorAll(
    'button, input, a, select, textarea, [onclick], [role=button], ' +
    '[role=checkbox], [role=tab], [role=option], li'))
  .map(e => {
    const r = e.getBoundingClientRect();
    if (r.width < 4 || r.height < 4 || e.offsetParent === null) return null;
    return {k: e.tagName + '|' + (e.id || '') + '|' +
               ((e.innerText || e.value || '').trim().slice(0, 24)),
            x: r.left, y: r.top, w: r.width, h: r.height};
  }).filter(Boolean)
"""

PICK_JS = """
() => {
  const cands = Array.from(document.querySelectorAll(
    'button, input[type=checkbox], input[type=radio], [role=tab], [role=option], ' +
    'li[onclick], a[onclick], [onclick]')).filter(e => {
      const r = e.getBoundingClientRect();
      return r.width > 6 && r.height > 6 && e.offsetParent !== null &&
             !e.closest('#reward-display, #sync-task-cover');
    });
  if (!cands.length) return null;
  const e = cands[Math.floor(Math.random() * cands.length)];
  const r = e.getBoundingClientRect();
  return {x: r.left + r.width / 2, y: r.top + r.height / 2};
}
"""


def changed_boxes(before, after):
    """DOM ground truth: elements that appeared, disappeared or moved."""
    bmap = {e["k"]: e for e in before}
    amap = {e["k"]: e for e in after}
    out = []
    for k, e in amap.items():
        old = bmap.get(k)
        if old is None:
            out.append(e)
        elif (abs(old["x"] - e["x"]) > 5 or abs(old["y"] - e["y"]) > 5 or
              abs(old["w"] - e["w"]) > 5 or abs(old["h"] - e["h"]) > 5):
            out.append(e)
    for k, e in bmap.items():
        if k not in amap:
            out.append(e)
    return out


def run(n_tasks=14, out_path="p307_flyvision.json"):
    httpd = M.serve()
    from playwright.sync_api import sync_playwright
    rows = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 800, "height": 600})
        env = M.MiniWobEnv(page)
        tasks = M.TASKS + [t for t in M.TASKS][:0]
        for task in tasks[:n_tasks]:
            try:
                env.start(task)
            except Exception:
                continue
            page.wait_for_timeout(200)
            for kind in ("action", "scroll"):
                try:
                    s0 = page.screenshot()
                    before = page.evaluate(ELEMS_JS)
                    url0 = page.url
                    if kind == "action":
                        spot = page.evaluate(PICK_JS)
                        if not spot:
                            continue
                        page.mouse.click(spot["x"], spot["y"])
                    else:
                        page.evaluate("window.scrollBy(0, 320)")
                    page.wait_for_timeout(350)
                    s1 = page.screenshot()
                    after = page.evaluate(ELEMS_JS)
                    navigated = page.url != url0
                except Exception:
                    continue
                g0, g1 = gray(s0), gray(s1)
                t0 = time.perf_counter()
                d_raw = raw_diff(g0, g1)
                t1 = time.perf_counter()
                d_emd = emd(g0, g1)
                t2 = time.perf_counter()
                gt = dilate(box_mask(changed_boxes(before, after), g0.shape))
                if kind == "action" and not navigated and gt.sum() > 20:
                    h_raw, p_raw, r_raw = score(d_raw, gt)
                    h_emd, p_emd, r_emd = score(d_emd, gt)
                    rows.append({"task": task, "kind": kind,
                                 "hit_raw": h_raw, "hit_emd": h_emd,
                                 "prec_raw": round(p_raw, 3),
                                 "prec_emd": round(p_emd, 3),
                                 "rec_raw": round(r_raw, 3),
                                 "rec_emd": round(r_emd, 3),
                                 "area_raw": round(float(d_raw.mean()), 4),
                                 "area_emd": round(float(d_emd.mean()), 4),
                                 "ms_raw": round((t1 - t0) * 1000, 2),
                                 "ms_emd": round((t2 - t1) * 1000, 2)})
                elif kind == "scroll":
                    rows.append({"task": task, "kind": kind,
                                 "area_raw": round(float(d_raw.mean()), 4),
                                 "area_emd": round(float(d_emd.mean()), 4),
                                 "ms_raw": round((t1 - t0) * 1000, 2),
                                 "ms_emd": round((t2 - t1) * 1000, 2)})
        browser.close()
    httpd.shutdown()
    summary = summarize(rows)
    json.dump({"rows": rows, "summary": summary}, open(out_path, "w"),
              ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return summary


def _mean(vals):
    return round(float(np.mean(vals)), 3) if vals else 0.0


def summarize(rows):
    act = [r for r in rows if r["kind"] == "action"]
    scr = [r for r in rows if r["kind"] == "scroll"]
    return {
        "episodes": len(rows),
        "action": {
            "n": len(act),
            "hit_raw": _mean([r["hit_raw"] for r in act]),
            "hit_emd": _mean([r["hit_emd"] for r in act]),
            "precision_raw": _mean([r["prec_raw"] for r in act]),
            "precision_emd": _mean([r["prec_emd"] for r in act]),
            "recall_raw": _mean([r["rec_raw"] for r in act]),
            "recall_emd": _mean([r["rec_emd"] for r in act]),
            "detected_area_raw": _mean([r["area_raw"] for r in act]),
            "detected_area_emd": _mean([r["area_emd"] for r in act]),
            "ms_raw": _mean([r["ms_raw"] for r in act]),
            "ms_emd": _mean([r["ms_emd"] for r in act]),
        },
        "scroll": {
            "n": len(scr),
            "detected_area_raw": _mean([r["area_raw"] for r in scr]),
            "detected_area_emd": _mean([r["area_emd"] for r in scr]),
            "ms_raw": _mean([r["ms_raw"] for r in scr]),
            "ms_emd": _mean([r["ms_emd"] for r in scr]),
        },
    }


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 14
    run(n)
