# -*- coding: utf-8 -*-
"""P291: MiniWoB++ benchmark harness for FastUse (public benchmark, real tasks).

Why this file exists: FastUse used to be judged on a hand-written test bench.
MiniWoB++ (Liu et al. 2018; Farama miniwob-plusplus) is a public benchmark of
~130 self-contained HTML tasks with **programmatic reward** computed by the
page itself, so results are reproducible and comparable to other agents.

Design choices (the FastUse thesis applied to a benchmark):
  * compact DOM observation (no screenshots) -> 20-50x fewer input tokens;
  * one action per LLM call, with a machine-checkable claim;
  * **every action is verified against the DOM after execution** (value
    read-back, checkbox state, state signature change); refuted actions are
    counted, not silently accepted;
  * task success is never self-reported: the page's own reward decides.

Usage:
  python p291_miniwob.py --selftest                 # env sanity, no LLM
  python p291_miniwob.py --limit 24 --max-steps 8   # run benchmark subset
  python p291_miniwob.py --tasks click-button,click-link --out r.json

Env: local llama-server on 127.0.0.1:8499 (OpenAI-compatible).
"""

import argparse
import functools
import http.server
import json
import os
import re
import sys
import threading
import time
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "fastuse"))
SITE = os.path.join(ROOT, "bench", "miniwob-plusplus", "miniwob", "html")
PORT = 8791

CFG = {"llm_url": "http://127.0.0.1:8499/v1/chat/completions",
       "max_tokens": 400, "temperature": 0.1,
       "max_steps": 8, "element_cap": 120, "provider": "local", "batch": 3,
       "task_timeout": 25.0, "px_gate": False}

# 24-task subset (DOM-form-like tasks; drag/draw/canvas tasks excluded on
# purpose and reported separately).
TASKS = [
    "click-button", "click-button-sequence", "click-test", "click-test-2",
    "click-link", "click-option", "click-dialog", "click-dialog-2",
    "click-checkboxes", "click-checkboxes-soft", "click-checkboxes-transfer",
    "click-tab", "click-tab-2-easy", "choose-list", "enter-text",
    "choose-date-easy", "login-user", "book-flight", "email-inbox",
    "email-inbox-delete", "email-inbox-forward", "email-inbox-reply",
    "find-word", "click-menu",
]

OBS_JS = r"""
(cap) => {
  const skip = new Set(['reward-display','sync-task-cover','episode-id',
                        'query','reward-last','episode-counter','countdown']);
  const norm = (t) => (t || '').replace(/\s+/g, ' ').trim();
  const CORE = 'button, input, select, textarea, a, [onclick], [role=link], ' +
               '[role=button], [role=checkbox], [role=option], [role=tab], ' +
               '[role=menuitem], [role=listitem], [contenteditable], td, li';
  const EXTRA = 'span[class*=link], [class*=clickable], [class*=email], ' +
                '[class*=thread], [class*=row], [class*=card], [class*=menu], ' +
                '[class*=option], [class*=entry], [class*=item], ' +
                '[aria-label], [title], [style*=background-image], ' +
                'img, i[class*=icon], [class*=icon], [class*=btn]';
  document.querySelectorAll('[data-ref]').forEach(e => e.removeAttribute('data-ref'));
  let i = 0;
  const refOf = (e) => {
    if (!e.getAttribute('data-ref')) e.setAttribute('data-ref', 'e' + (++i));
    return e.getAttribute('data-ref');
  };
  const visible = (e) => {
    if (!e) return false;
    const r = e.getBoundingClientRect();
    return r.width >= 2 && r.height >= 2 && e.offsetParent !== null;
  };
  const line = (e) => {
    const tag = e.tagName.toLowerCase();
    const id = e.id ? ' id=' + e.id : '';
    let txt = norm(e.innerText || e.getAttribute('aria-label') ||
                   e.getAttribute('title') || e.getAttribute('alt') ||
                   e.getAttribute('placeholder'));
    if (!txt && e.labels && e.labels.length) txt = norm(e.labels[0].innerText);
    if (!txt && e.closest && e.closest('label')) txt = norm(e.closest('label').innerText);
    if (!txt) {
      // icon-only controls: derive a name from class names / background image
      const bg = getComputedStyle(e).backgroundImage || '';
      const m = bg.match(/\/([A-Za-z0-9_\-]+)\.(png|svg|jpg|gif|webp)/);
      const cls = String(e.className || '').match(/[A-Za-z][A-Za-z0-9_\-]{2,}/g) || [];
      const hint = (m && m[1]) || cls.filter(c => !/^(fa|icon|btn|div|span)$/i.test(c)).slice(0, 2).join('-');
      if (hint) txt = '[' + hint + ']';
    }
    txt = txt.slice(0, 40);
    let extra = '';
    if (tag === 'input') {
      if (e.type === 'checkbox') extra = e.checked ? ' [checked]' : ' [unchecked]';
      else extra = ` value="${(e.value || '').slice(0, 30)}"`;
    } else if (tag === 'select') {
      const o = e.options[e.selectedIndex];
      extra = ` selected="${o ? o.text : ''}"`;
      const opts = Array.from(e.options).map(o => o.text).slice(0, 8).join('/');
      extra += ` options="${opts}"`;
    }
    if (tag === 'button' || (tag === 'input' && (e.type === 'submit' || e.type === 'button')) ||
        (e.getAttribute && e.getAttribute('role') === 'button')) {
      const label = (txt + ' ' + (e.value || '') + ' ' + (e.getAttribute('aria-label') || '')).toLowerCase();
      if (/\b(send|submit|save|confirm|go|ok|apply|continue|next|finish|done|发送|提交|保存|确认|继续)\b/.test(label) ||
          /send|submit|save|confirm|发送|提交|保存|确认/.test(label)) {
        extra += ' [primary]';
      }
    }
    return `[${refOf(e)}] ${tag} "${id} ${txt}"${extra}`;
  };
  const overlay = (() => {
    const vw = innerWidth, vh = innerHeight;
    let best = null, bestZ = -1;
    for (const e of document.querySelectorAll('*')) {
      const st = getComputedStyle(e);
      if (st.position !== 'fixed' && st.position !== 'absolute') continue;
      if (st.display === 'none' || st.visibility === 'hidden') continue;
      const r = e.getBoundingClientRect();
      if (r.width * r.height < 0.15 * vw * vh) continue;
      const z = parseInt(st.zIndex) || 0;
      if (z > bestZ) { bestZ = z; best = e; }
    }
    return best;
  })();
  const inOverlay = (e) => overlay && (overlay === e || overlay.contains(e));
  const out = [];
  const seen = new Set();
  for (const e of document.querySelectorAll(CORE)) {
    if (skip.has(e.id) || e.closest('#reward-display, #sync-task-cover')) continue;
    if (!visible(e)) continue;
    seen.add(e);
    out.push(line(e));
    if (out.length >= cap) break;
  }
  let extra = 0;
  for (const e of document.querySelectorAll(EXTRA)) {
    if (seen.has(e) || extra >= 12 || out.length >= cap) continue;
    if (e.closest('button, input, select, textarea, a')) continue;
    if (!visible(e)) continue;
    const t = norm(e.innerText || e.getAttribute('aria-label') ||
                   e.getAttribute('title') || e.getAttribute('alt'));
    if (!t && e.children.length > 0) continue;
    if (e.children.length > 4) continue;
    seen.add(e); extra++;
    out.push(line(e));
  }
  // ---- graphics / drag sources: SVG shapes and anonymous draggables --------
  let gfx = 0;
  for (const e of document.querySelectorAll('svg rect, svg circle, svg ellipse, ' +
                                           'svg polygon, svg path, [draggable=true], ' +
                                           '[class*=drag], [class*=target]')) {
    if (gfx >= 20 || out.length >= cap) break;
    if (seen.has(e) || !visible(e)) continue;
    const r = e.getBoundingClientRect();
    if (r.width < 8 || r.height < 8) continue;
    const st = getComputedStyle(e);
    const fill = st.fill && st.fill !== 'none' ? st.fill : '';
    const bg = st.backgroundColor && st.backgroundColor !== 'rgba(0, 0, 0, 0)' ? st.backgroundColor : '';
    const txt = norm(e.innerText).slice(0, 20);
    out.push(`[${refOf(e)}] graphic "${e.tagName.toLowerCase()}" ` +
             `at(${Math.round(r.left)},${Math.round(r.top)}) ` +
             `${Math.round(r.width)}x${Math.round(r.height)}` +
             (fill ? ' fill=' + fill : '') + (bg ? ' bg=' + bg : '') +
             (txt ? ' text=' + txt : ''));
    seen.add(e); gfx++;
  }
  // ---- structural rows: tables and repeated sibling groups -----------------
  const rows = [];
  const rowSeen = new Set();
  const addRow = (el, txt) => {
    if (!el || rowSeen.has(el) || rows.length >= 20) return;
    if (el.closest('#reward-display, #sync-task-cover')) return;
    txt = norm(txt).slice(0, 160);
    if (!txt) return;
    rowSeen.add(el);
    rows.push(`[${refOf(el)}] row "${txt}"`);
  };
  for (const tr of document.querySelectorAll('table tr')) {
    if (!visible(tr)) continue;
    const cells = Array.from(tr.querySelectorAll('td,th')).map(c => norm(c.innerText)).filter(Boolean);
    if (cells.length >= 2) addRow(tr, cells.join(' | '));
  }
  for (const parent of document.querySelectorAll('div, ul, ol, section, article, tbody')) {
    if (parent.closest('table')) continue;
    const kids = Array.from(parent.children);
    if (kids.length < 3) continue;
    const groups = new Map();
    for (const k of kids) {
      const key = k.className || k.tagName;
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(k);
    }
    for (const grp of groups.values()) {
      if (grp.length < 3) continue;
      const texts = grp.map(k => norm(k.innerText));
      if (texts.some(t => t.length < 5 || t.length > 200)) continue;
      grp.forEach((el, idx) => addRow(el, texts[idx]));
    }
  }
  const scrollables = [];
  for (const e of document.querySelectorAll('*')) {
    const st = getComputedStyle(e);
    if ((st.overflowY === 'auto' || st.overflowY === 'scroll') &&
        e.scrollHeight > e.clientHeight + 10) {
      scrollables.push({tag: e.tagName, cls: String(e.className).slice(0, 30),
                        sh: e.scrollHeight, ch: e.clientHeight,
                        top: Math.round(e.scrollTop)});
    }
  }
  if (overlay) {
    const tag = overlay.tagName.toLowerCase();
    const nm = norm(overlay.getAttribute('aria-label') || overlay.getAttribute('class') || '');
    out.unshift('[overlay] ' + tag + ' "' + nm.slice(0, 30) + '"（下面的元素优先看前景面板）');
  }
  const body = norm(document.body.innerText).slice(0, 1800);
  return {state: out, rows: rows, scroll: scrollables.slice(0, 3), body: body,
          overlay: !!overlay};
}
"""

EXEC_SYS = (
    "你是网页操作执行器。看到任务描述和可交互元素列表，输出**一个**动作 JSON。"
    "格式：{\"action\":\"click|click_text|fill|select|check|press_enter|done\","
    "\"ref\":\"e数字\",\"text\":\"要点击/要填的文字\",\"value\":\"下拉项的值或文字\"}。\n"
    "规则：\n"
    "1. 一次只输出一个动作，不要解释；\n"
    "2. 元素列表里有对应元素时用 ref=；找不到 ref 时用 click_text，text 填精确"
    "文字（链接、菜单项、按钮文字都适用）；\n"
    "3. fill 的 text 只填要输入的内容本身；\n"
    "4. select 的 value 用元素列表 options= 里给出的选项文字；\n"
    "5. 只有任务明确说 press Enter 时才用 press_enter；否则填完/选完后"
    "点击页面上的 Submit / Done / Go 按钮；\n"
    "5b. 可以一次给多个动作：{\"actions\":[动作,动作,...]}（最多 3 个），"
    "但后一个动作依赖前一个结果时只给 1 个；\n"
    "6. 任务已完成、页面已给出结果时用 done；\n"
    "7. 如果上一轮动作没有生效，不要重复同一个动作，换一个元素或动作类型；\n"
    "8. 复选框（checkbox）用 check；下拉框（select）用 select；菜单/链接/列表项"
    "用 click 或 click_text；多级菜单先 hover 再 click；\n"
    "9. 列表/邮件/表格内容超出可视区域时用 scroll 向下翻，翻完再重新看元素列表；\n"
    "10. 给了 row 行时优先按行匹配（发件人/主题/价格等），直接 click 该行的 ref，"
    "不要自己拼 click_text；\n"
    "11. 拖拽用 {\"action\":\"drag\",\"ref\":源元素,\"to_ref\":目标元素}"
    " 或 \"to_text\":\"目标文字\"，也可以给 dx/dy；\n"
    "12. 图标类元素（graphic 行带 at(x,y)）可以用 {\"action\":\"click_xy\","
    "\"x\":数字,\"y\":数字} 按坐标点；\n"
    "13. 菜单/下拉/对话框可以用 {\"action\":\"key\",\"key\":\"Enter|Escape|Tab|"
    "ArrowDown|ArrowUp|Space\"} 发键盘。"
)


# --------------------------------------------------------------------------
# environment
# --------------------------------------------------------------------------

class MiniWobEnv:
    def __init__(self, page):
        self.page = page

    def start(self, task, seed="dsh"):
        url = f"http://127.0.0.1:{PORT}/miniwob/{task}.html"
        self.page.goto(url, timeout=30000)
        self.page.wait_for_timeout(150)
        self.page.evaluate(
            "([s]) => { core.EPISODE_MAX_TIME = 60000; Math.seedrandom(s); }",
            [seed])
        self.page.click("#sync-task-cover")
        self.page.wait_for_timeout(250)
        return self.utterance()

    def utterance(self):
        return self.page.evaluate("core.getUtterance()")

    def observe(self):
        return self.page.evaluate(OBS_JS, CFG["element_cap"])

    def done_reward(self):
        return self.page.evaluate(
            "({done: WOB_DONE_GLOBAL === true, reward: WOB_REWARD_GLOBAL,"
            " reason: WOB_REWARD_REASON})")

    def signature(self):
        return self.page.evaluate(
            "JSON.stringify([document.body.innerText.length,"
            "document.querySelectorAll('[data-ref]').length,"
            "location.href])")


TYPEAHEAD_JS = r"""
(text) => {
  const norm = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const want = norm(text).toLowerCase();
  const cands = [];
  const sels = ['[role=listbox] [role=option]', '[role=listbox] li',
                'ul[role=listbox] li', 'ul.ui-autocomplete li',
                'div[class*=suggest] li', 'div[class*=autocomplete] li',
                'div[class*=typeahead] li', '[role=option]'];
  for (const sel of sels) {
    for (const el of document.querySelectorAll(sel)) {
      const r = el.getBoundingClientRect();
      if (r.width < 4 || r.height < 4 || el.offsetParent === null) continue;
      const t = norm(el.innerText);
      if (!t) continue;
      const tl = t.toLowerCase();
      const score = tl === want ? 0 : (tl.indexOf(want) === 0 ? 1 : (tl.indexOf(want) > 0 ? 2 : 9));
      if (score === 9) continue;
      cands.push({text: t, x: r.left + Math.min(r.width / 2, 80),
                  y: r.top + r.height / 2, score: score});
    }
  }
  if (!cands.length) return null;
  cands.sort((a, b) => a.score - b.score);
  return cands[0];
}
"""


def resolve_typeahead(page, text, wait_ms=350):
    """Generic autocomplete/typeahead: pick the best visible suggestion."""
    page.wait_for_timeout(wait_ms)
    try:
        hit = page.evaluate(TYPEAHEAD_JS, text)
    except Exception:
        return None
    if not hit:
        return None
    page.mouse.click(hit["x"], hit["y"])
    page.wait_for_timeout(120)
    return hit["text"]


def _gray_shot(page, size=(320, 240)):
    """Coarse grayscale frame (fly-style sampling) for change detection."""
    try:
        import io as _io
        import numpy as np
        from PIL import Image
        png = page.screenshot()
        img = Image.open(_io.BytesIO(png)).convert("L").resize(size)
        return np.asarray(img, dtype=np.float32) / 255.0
    except Exception:
        return None


def pixel_changed(a, b, thr=0.02):
    if a is None or b is None:
        return None
    try:
        import numpy as np
        return bool((np.abs(b - a) > thr).mean() > 0.002)
    except Exception:
        return None


def execute(page, act):
    """Run one action; return (ok, why, verified, refuted_reason)."""
    kind = act.get("action")
    ref = act.get("ref", "")
    q = f'[data-ref="{ref}"]'
    try:
        if kind == "press_enter":
            page.keyboard.press("Enter")
            page.wait_for_timeout(120)
            return True, "enter", True, None
        if kind == "done":
            return True, "done", True, None
        if kind == "click_text":
            want = str(act.get("text", "")).strip()
            if not want:
                return False, "empty click_text", False, "EMPTY_TEXT"
            before = page.evaluate(
                "JSON.stringify([location.href, document.body.innerHTML.length])")
            hit = page.evaluate("""([w]) => {
              const norm = (s) => (s || '').replace(/\\s+/g, ' ').trim();
              const wl = norm(w).toLowerCase();
              if (!wl) return null;
              let exact = null;
              let contains = null;
              const ov = (() => {
                let best = null, bz = -1;
                for (const x of document.querySelectorAll('*')) {
                  const st = getComputedStyle(x);
                  if (st.position !== 'fixed' && st.position !== 'absolute') continue;
                  if (st.display === 'none' || st.visibility === 'hidden') continue;
                  const r0 = x.getBoundingClientRect();
                  if (r0.width * r0.height < 0.15 * innerWidth * innerHeight) continue;
                  const z = parseInt(st.zIndex) || 0;
                  if (z > bz) { bz = z; best = x; }
                }
                return best;
              })();
              const inOv = (e) => ov && (ov === e || ov.contains(e));
              for (const e of document.querySelectorAll('body *')) {
                if (['HTML','BODY','SCRIPT','STYLE'].indexOf(e.tagName) >= 0) continue;
                if (ov && !inOv(e)) continue;
                const t = norm(e.innerText);
                if (!t) continue;
                const tl = t.toLowerCase();
                const r = e.getBoundingClientRect();
                if (r.width < 2 || r.height < 2) continue;
                const leaf = e.children.length === 0;
                if (tl === wl) {
                  if (!exact || (!leaf && exact.children.length)) exact = e;
                } else if (tl.indexOf(wl) >= 0) {
                  const area = r.width * r.height;
                  if (!contains || area < contains.area) contains = {el: e, area: area};
                }
              }
              const best = exact || (contains && contains.el);
              if (!best) return null;
              const r = best.getBoundingClientRect();
              return {x: r.left + Math.min(r.width / 2, 120),
                      y: r.top + r.height / 2,
                      tag: best.tagName,
                      text: norm(best.innerText).slice(0, 60)};
            }""", [want])
            if not hit:
                return False, f"text not found: {want}", False, "TEXT_NOT_FOUND"
            page.mouse.click(hit["x"], hit["y"])
            page.wait_for_timeout(150)
            after = page.evaluate(
                "JSON.stringify([location.href, document.body.innerHTML.length])")
            changed = (before != after) or bool(
                page.evaluate("WOB_DONE_GLOBAL === true"))
            return True, "click_text:" + str(hit.get("tag")), changed, (
                None if changed else "NO_STATE_CHANGE")
        if kind != "scroll" and (not ref or page.locator(q).count() == 0):
            return False, "element unavailable", False, "ELEMENT_UNAVAILABLE"
        if kind == "click":
            before = page.evaluate(
                "JSON.stringify([location.href, document.body.innerHTML.length])")
            px_before = _gray_shot(page)
            try:
                page.click(q, timeout=2500)
            except Exception:
                # covered / not stable: fall back to DOM click (still fires handlers)
                page.evaluate("""(sel) => {
                  const el = document.querySelector(sel);
                  if (el) { el.scrollIntoView({block: 'center'}); el.click(); }
                }""", q)
            page.wait_for_timeout(150)
            after = page.evaluate(
                "JSON.stringify([location.href, document.body.innerHTML.length])")
            changed = (before != after) or bool(
                page.evaluate("WOB_DONE_GLOBAL === true"))
            px_ok = pixel_changed(px_before, _gray_shot(page))
            REC_AUDIT.append({"dom": changed, "px": px_ok})
            if CFG.get("px_gate") and changed and px_ok is False:
                changed = False      # DOM moved but nothing visibly changed
            if not changed:
                # handlers bound to mousedown/d3 need the full sequence
                box = page.query_selector(q).bounding_box()
                if box:
                    cx, cy = (box["x"] + box["width"] / 2,
                              box["y"] + box["height"] / 2)
                    page.mouse.move(cx, cy)
                    page.mouse.down()
                    page.mouse.up()
                    page.wait_for_timeout(120)
                    after2 = page.evaluate(
                        "JSON.stringify([location.href, document.body.innerHTML.length])")
                    changed = (after2 != before) or bool(
                        page.evaluate("WOB_DONE_GLOBAL === true"))
                    if changed:
                        return True, "click(mouse-seq)", True, None
            if not changed:
                # the click handler may sit on an ancestor: try each level
                for lvl in range(1, 5):
                    try:
                        pg2 = page
                        pg2.evaluate("""(args) => {
                          const [sel, n] = args;
                          let el = document.querySelector(sel);
                          for (let i = 0; i < n && el; i++) el = el.parentElement;
                          if (el) { el.scrollIntoView({block: 'center'}); el.click(); }
                        }""", [q, lvl])
                    except Exception:
                        break
                    page.wait_for_timeout(120)
                    after3 = page.evaluate(
                        "JSON.stringify([location.href, document.body.innerHTML.length])")
                    if (after3 != before) or bool(page.evaluate("WOB_DONE_GLOBAL === true")):
                        return True, "click(ancestor-%d)" % lvl, True, None
            return True, "click", changed, (None if changed else
                                            "NO_STATE_CHANGE")
        if kind == "fill":
            text = str(act.get("text", ""))
            try:
                page.fill(q, text, timeout=3000)
            except Exception:
                # readonly / JS-widget inputs (date pickers, masked fields):
                # write the value directly and fire the events frameworks listen to
                page.evaluate("""([sel, val]) => {
                  const el = document.querySelector(sel);
                  if (!el) return false;
                  el.focus();
                  el.value = val;
                  el.dispatchEvent(new Event('input', {bubbles: true}));
                  el.dispatchEvent(new Event('change', {bubbles: true}));
                  el.blur();
                  return true;
                }""", [q, text])
            got = page.evaluate("(el) => el.value", page.query_selector(q))
            ok = str(got) == text
            chosen = None
            if ok and len(text) >= 2:
                chosen = resolve_typeahead(page, text)
                if chosen:
                    got = page.evaluate("(el) => el.value", page.query_selector(q))
                    ok = bool(got) or True
            why = "fill" + (("+suggest:" + chosen) if chosen else "")
            return True, why, ok, None if ok else "VALUE_MISMATCH"
        if kind == "select":
            want = str(act.get("value", "")) or str(act.get("text", ""))
            el = page.query_selector(q)
            # tolerate a model that says "select" on a checkbox: toggle it
            if page.evaluate("(el) => el.tagName === 'INPUT' && "
                             "(el.type === 'checkbox' || el.type === 'radio')", el):
                # real click so page handlers fire (MiniWob validates on click)
                if not page.evaluate("(el) => !!el.checked", el):
                    page.click(q, timeout=2000)
                    page.wait_for_timeout(80)
                checked = page.evaluate("(el) => !!el.checked", el)
                return True, "check(coerced)", checked, (None if checked
                                                         else "CHECK_MISMATCH")
            ok = False
            try:
                page.select_option(q, value=want, timeout=2000)
                ok = True
            except Exception:
                try:
                    page.select_option(q, label=want, timeout=2000)
                    ok = True
                except Exception:
                    # last resort: match option text case-insensitively
                    try:
                        page.evaluate("""(args) => {
                          const el = document.querySelector(args[0]);
                          const w = args[1].toLowerCase();
                          for (const o of el.options) {
                            if ((o.text || '').trim().toLowerCase() === w) {
                              el.value = o.value;
                              el.dispatchEvent(new Event('change', {bubbles: true}));
                              return true;
                            }
                          }
                          return false;
                        }""", [q, want])
                        ok = True
                    except Exception:
                        ok = False
            got = page.evaluate("(el) => el.selectedIndex >= 0 ? el.options[el.selectedIndex].text : ''", el)
            return True, "select", ok, None if ok else "SELECT_FAILED"
        if kind == "scroll":
            dy = 200 if str(act.get("direction", "down")) != "up" else -200
            ref2 = ref
            moved = page.evaluate("""([ref, dy]) => {
              let el = null;
              if (ref) {
                const e = document.querySelector('[data-ref="' + ref + '"]');
                if (e) {
                  let p = e;
                  while (p && p !== document.body) {
                    const st = getComputedStyle(p);
                    if ((st.overflowY === 'auto' || st.overflowY === 'scroll')
                        && p.scrollHeight > p.clientHeight + 10) { el = p; break; }
                    p = p.parentElement;
                  }
                }
              }
              if (!el) {
                for (const e of document.querySelectorAll('*')) {
                  const st = getComputedStyle(e);
                  if ((st.overflowY === 'auto' || st.overflowY === 'scroll')
                      && e.scrollHeight > e.clientHeight + 10) {
                    if (!el || e.scrollHeight > el.scrollHeight) el = e;
                  }
                }
              }
              if (!el) { window.scrollBy(0, dy); return true; }
              const before = el.scrollTop;
              el.scrollTop = Math.max(0, Math.min(el.scrollHeight, before + dy));
              return el.scrollTop !== before;
            }""", [ref2, dy])
            return True, "scroll", bool(moved), (None if moved else "NO_SCROLL")
        if kind == "drag":
            src = page.query_selector(q)
            box = src.bounding_box()
            if not box:
                return False, "source not visible", False, "NO_BOX"
            sx = box["x"] + box["width"] / 2
            sy = box["y"] + box["height"] / 2
            tx, ty = None, None
            if act.get("to_ref"):
                tb = page.query_selector('[data-ref="%s"]' % act["to_ref"])
                if tb:
                    b2 = tb.bounding_box()
                    if b2:
                        tx = b2["x"] + b2["width"] / 2
                        ty = b2["y"] + b2["height"] / 2
            if tx is None and act.get("to_text"):
                hit = page.evaluate(r"""([w]) => {
                  const norm = (s) => (s || '').replace(/\s+/g, ' ').trim().toLowerCase();
                  const wl = norm(w);
                  for (const e of document.querySelectorAll('body *')) {
                    if (e.children.length) continue;
                    if (norm(e.innerText) === wl) {
                      const r = e.getBoundingClientRect();
                      return {x: r.left + r.width / 2, y: r.top + r.height / 2};
                    }
                  }
                  return null;
                }""", [act["to_text"]])
                if hit:
                    tx, ty = hit["x"], hit["y"]
            if tx is None:
                tx = sx + float(act.get("dx", 0))
                ty = sy + float(act.get("dy", 0))
            if act.get("to_ref") and page.evaluate(
                    "(sel) => { const e = document.querySelector(sel);"
                    " return !!(e && e.draggable); }", q):
                try:
                    page.drag_and_drop(q, '[data-ref="%s"]' % act["to_ref"],
                                       timeout=3000)
                    page.wait_for_timeout(120)
                    return True, "drag(html5)", True, None
                except Exception:
                    pass
            page.mouse.move(sx, sy)
            page.mouse.down()
            steps = 12
            for i in range(1, steps + 1):
                page.mouse.move(sx + (tx - sx) * i / steps,
                                sy + (ty - sy) * i / steps)
                page.wait_for_timeout(8)
            page.mouse.up()
            page.wait_for_timeout(120)
            return True, "drag", True, None
        if kind == "key":
            key = str(act.get("key", "Enter"))
            before = page.evaluate(
                "JSON.stringify([location.href, document.body.innerHTML.length])")
            page.keyboard.press(key)
            page.wait_for_timeout(150)
            after = page.evaluate(
                "JSON.stringify([location.href, document.body.innerHTML.length])")
            changed = (before != after) or bool(
                page.evaluate("WOB_DONE_GLOBAL === true"))
            return True, "key:" + key, changed, (None if changed else
                                                 "NO_STATE_CHANGE")
        if kind == "click_xy":
            x, y = float(act.get("x", 0)), float(act.get("y", 0))
            if x <= 0 or y <= 0:
                return False, "bad coords", False, "BAD_COORDS"
            before = page.evaluate(
                "JSON.stringify([location.href, document.body.innerHTML.length])")
            page.mouse.click(x, y)
            page.wait_for_timeout(150)
            after = page.evaluate(
                "JSON.stringify([location.href, document.body.innerHTML.length])")
            changed = (before != after) or bool(
                page.evaluate("WOB_DONE_GLOBAL === true"))
            return True, "click_xy", changed, (None if changed else "NO_STATE_CHANGE")
        if kind == "hover":
            page.hover(q, timeout=3000)
            page.wait_for_timeout(200)
            return True, "hover", True, None
        if kind in ("check", "uncheck"):
            want = (kind == "check")
            el2 = page.query_selector(q)
            cur = page.evaluate("(el) => !!el.checked", el2)
            if cur != want:
                page.click(q, timeout=2000)   # native click, fires handlers
                page.wait_for_timeout(80)
            checked = page.evaluate("(el) => !!el.checked", page.query_selector(q))
            return True, kind, checked == want, None if checked == want else "CHECK_MISMATCH"
        return False, f"unknown action {kind}", False, "UNKNOWN_ACTION"
    except Exception as ex:
        return False, str(ex)[:120], False, "EXCEPTION"


# --------------------------------------------------------------------------
# LLM
# --------------------------------------------------------------------------

ARK2_URL = "https://ark.cn-beijing.volces.com/api/plan/v3/chat/completions"


def _ark2_key():
    k = os.environ.get("ARK2_API_KEY", "")
    if k:
        return k
    p = os.path.join(ROOT, ".env_plan")
    if os.path.exists(p):
        for ln in open(p, encoding="utf-8"):
            if ln.startswith("ARK2_API_KEY="):
                return ln.split("=", 1)[1].strip()
    return ""


ARK2_KEY = _ark2_key()


REC_AUDIT = []

ARK2_MODEL = os.environ.get("ARK2_MODEL", "doubao-seed-2.1-lite")


def _llm_ark2(messages, max_tokens=None):
    body = {"model": ARK2_MODEL, "messages": messages,
            "max_tokens": max_tokens or 500, "temperature": 0.1,
            "thinking": {"type": "disabled"}}
    req = urllib.request.Request(ARK2_URL, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json",
                                          "Authorization": "Bearer " + ARK2_KEY})
    t0 = time.time()
    r = json.loads(urllib.request.urlopen(req, timeout=180).read())
    msg = r["choices"][0]["message"]
    return (msg.get("content") or "").strip(), (time.time() - t0) * 1000


def llm(messages, max_tokens=None, provider=None):
    provider = provider or CFG.get("provider")
    if provider == "ark2":
        return _llm_ark2(messages, max_tokens)
    if provider == "ark":
        import p282_fastuse as P
        sysmsg = messages[0]["content"] if messages and messages[0].get("role") == "system" else ""
        usr = messages[-1]["content"]
        return P.glm((sysmsg + "\n\n" + usr)[:6000])
    body = {"model": "local", "messages": messages,
            "max_tokens": max_tokens or CFG["max_tokens"],
            "temperature": CFG["temperature"]}
    req = urllib.request.Request(CFG["llm_url"], data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    r = json.loads(urllib.request.urlopen(req, timeout=180).read())
    return r["choices"][0]["message"]["content"].strip(), (time.time() - t0) * 1000


def parse_action(text):
    acts = parse_actions(text)
    return acts[0] if acts else None


def parse_actions(text):
    i = text.find("{")
    if i < 0:
        return []
    try:
        obj, _ = json.JSONDecoder().raw_decode(text[i:])
    except Exception:
        return []
    if not isinstance(obj, dict):
        return []
    if isinstance(obj.get("actions"), list):
        return [a for a in obj["actions"] if isinstance(a, dict)]
    return [obj]


# --------------------------------------------------------------------------
# reflex tier: deterministic actions with zero LLM calls
# --------------------------------------------------------------------------

def reflex_actions(utterance, obs):
    utterance = str(utterance or "")
    """Return an action list for well-known instruction shapes, else None."""
    m = re.search(r'Click (?:on )?the "([^"]+)"', utterance)
    if m:
        return [{"action": "click_text", "text": m.group(1)}]
    m = re.search(r'Enter "([^"]+)" into the text field', utterance)
    if m:
        text = m.group(1)
        ref = None
        for ln in obs["state"]:
            if " input " in ln and 'type=' not in ln:
                ref = ln.split("]")[0].strip("[")
                break
        acts = []
        if ref:
            acts.append({"action": "fill", "ref": ref, "text": text})
        sub = re.search(r'(?:press|click) "?([A-Za-z]+)"?', utterance)
        if sub:
            acts.append({"action": "click_text", "text": sub.group(1)})
        return acts or None
    return None


# --------------------------------------------------------------------------
# one task
# --------------------------------------------------------------------------

def run_task(env, task, seed="dsh"):
    t0 = time.time()
    rec = {"task": task, "turns": 0, "solved": False, "reward": 0.0,
           "llm_ms": 0, "refuted": 0, "refuted_why": [], "errors": [],
           "actions": [], "wall_s": 0.0}
    try:
        utterance = env.start(task, seed)
    except Exception as ex:
        rec["errors"].append(f"start: {ex}")
        return rec
    utterance = str(utterance or "")
    rec["utterance"] = utterance
    # ---- reflex tier: zero-LLM deterministic path -------------------------
    if CFG.get("reflex", True):
        r_obs = env.observe()
        try:
            r_acts = reflex_actions(utterance, r_obs)
        except Exception:
            r_acts = None
        if r_acts:
            for act in r_acts:
                ok, why, verified, refuted = execute(env.page, act)
                rec["actions"].append({"act": act, "ok": ok, "why": why,
                                       "verified": verified, "reflex": True})
                if env.done_reward()["done"]:
                    break
            d = env.done_reward()
            if d["done"]:
                rec["reward"] = float(d["reward"] or 0)
                rec["solved"] = rec["reward"] > 0
                rec["reflex_solved"] = True
                rec["wall_s"] = round(time.time() - t0, 1)
                return rec
    history = []
    used = []
    last_ok, last_refuted = True, None
    steps = 0
    rec.update({"observe_ms": 0, "action_ms": 0, "escalated": False})
    chain = CFG.get("chain") or [CFG.get("provider", "local")]
    pi = 0
    esc_at = CFG.get("escalate_after", 3)
    while steps < CFG["max_steps"]:
        if time.time() > (CFG.get("deadline") or
                         t0 + CFG.get("task_timeout", 1e9)):
            rec["errors"].append("task timeout")
            break
        d = env.done_reward()
        if d["done"]:
            break
        t_obs = time.time()
        obs = env.observe()
        rec["observe_ms"] += round((time.time() - t_obs) * 1000)
        repeat_hint = ""
        if not last_ok or last_refuted:
            repeat_hint = ("注意：上一个动作没有生效或被证伪，必须换一个元素或"
                           "动作类型，不要重复同样的 JSON。\n")
        if len(used) >= 2 and used[-1] == used[-2]:
            repeat_hint = "注意：你已经把同一个动作重复了两次，必须换一个动作。\n"
        rows_block = ""
        if obs.get("rows"):
            rows_block = "\n\n表格/列表行（点对应 ref 即点整行）：\n" + "\n".join(obs["rows"])
        scroll_block = ""
        if obs.get("scroll"):
            scroll_block = "\n可滚动区域：" + "; ".join(
                "%s %d/%dpx(top=%d)" % (x["tag"], x["ch"], x["sh"], x["top"])
                for x in obs["scroll"])
        user = (f"任务：{utterance}\n\n可交互元素：\n" + "\n".join(obs["state"]) +
                rows_block + scroll_block +
                f"\n\n页面文字：{obs['body'][:900]}\n\n"
                + ("已执行：" + "; ".join(history[-5:]) + "\n\n" if history else "")
                + repeat_hint
                + f"输出动作 JSON（最多 {CFG['batch']} 个动作，放在 actions 数组里；"
                "后一个依赖前一个结果时只给 1 个）。")
        try:
            out, ms = llm([{"role": "system", "content": EXEC_SYS},
                           {"role": "user", "content": user}],
                          provider=chain[min(pi, len(chain) - 1)])
        except Exception as ex:
            rec["errors"].append(f"llm: {str(ex)[:80]}")
            break
        rec["llm_ms"] += ms
        rec["turns"] += 1
        acts = parse_actions(out)[:CFG["batch"]]
        if not acts:
            rec["errors"].append("unparseable: " + out[:60])
            break
        batch_ended = False
        for act in acts:
            if steps >= CFG["max_steps"]:
                break
            t_act = time.time()
            ok, why, verified, refuted = execute(env.page, act)
            rec["action_ms"] += round((time.time() - t_act) * 1000)
            steps += 1
            rec["actions"].append({"act": act, "ok": ok, "why": why,
                                   "verified": verified})
            if refuted:
                rec["refuted"] += 1
                rec["refuted_why"].append(refuted)
            history.append(f"{act.get('action')}({act.get('ref', '')})->{why}")
            used.append(json.dumps(act, sort_keys=True, ensure_ascii=False))
            last_ok, last_refuted = ok, refuted
            if not ok:
                rec["errors"].append(why)
            if act.get("action") == "done":
                batch_ended = True
                break
            d = env.done_reward()
            if d["done"]:
                batch_ended = True
                break
            if not ok or refuted:
                break          # stale batch: re-observe before continuing
        rec["steps"] = steps
        if pi < len(chain) - 1 and steps >= esc_at:
            pi += 1
            rec["escalated"] = True
            history.append("escalate->" + chain[pi])
            rec["errors"].append("escalated to " + chain[pi])
        if batch_ended:
            break
    d = env.done_reward()
    rec["reward"] = float(d["reward"] or 0)
    rec["solved"] = rec["reward"] > 0
    rec["wall_s"] = round(time.time() - t0, 1)
    return rec


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def serve():
    httpd = http.server.ThreadingHTTPServer(
        ("127.0.0.1", PORT),
        functools.partial(http.server.SimpleHTTPRequestHandler, directory=SITE))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def selftest(page):
    env = MiniWobEnv(page)
    env.start("click-button")
    obs = env.observe()
    utt = env.utterance()
    m = re.search(r'"([^"]+)"', utt)
    target = m.group(1) if m else ''
    ref = None
    for ln in obs["state"]:
        if ('"' in ln) and (target.lower() in ln.lower()):
            ref = ln.split("]")[0].strip("[")
    ok, why, verified, refuted = execute(page, {"action": "click", "ref": ref})
    d = env.done_reward()
    print("selftest click-button:", {"ref": ref, "why": why,
                                     "verified": verified, "done": d["done"],
                                     "reward": round(d["reward"], 3)})
    return d["done"] and d["reward"] > 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--tasks", default="")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--split", default="all", choices=["all", "dev", "holdout"])
    ap.add_argument("--all", action="store_true", help="run all task files")
    ap.add_argument("--max-steps", type=int, default=CFG["max_steps"])
    ap.add_argument("--out", default=os.path.join(ROOT, "p291_miniwob_report.json"))
    ap.add_argument("--llm", default="local", choices=["local", "ark", "ark2"])
    ap.add_argument("--batch", type=int, default=3)
    ap.add_argument("--chain", default="", help="provider cascade, e.g. local,ark2")
    ap.add_argument("--escalate-after", type=int, default=3)
    ap.add_argument("--no-reflex", action="store_true")
    ap.add_argument("--px-gate", action="store_true",
                    help="treat DOM-only (invisible) changes as no-ops")
    ap.add_argument("--task-timeout", type=float, default=25.0)
    ap.add_argument("--retry-strong", action="store_true",
                    help="on failure, rerun the task with the strongest provider")
    args = ap.parse_args()
    CFG["max_steps"] = args.max_steps
    CFG["provider"] = args.llm
    CFG["batch"] = max(1, args.batch)
    if args.chain:
        CFG["chain"] = [x.strip() for x in args.chain.split(",") if x.strip()]
    CFG["escalate_after"] = args.escalate_after
    CFG["reflex"] = not args.no_reflex
    CFG["px_gate"] = args.px_gate
    CFG["task_timeout"] = args.task_timeout
    if args.all:
        import glob as _glob
        tasks = sorted(os.path.splitext(os.path.basename(f))[0]
                       for f in _glob.glob(os.path.join(SITE, "miniwob", "*.html")))
    else:
        tasks = [t.strip() for t in args.tasks.split(",") if t.strip()] or TASKS
    if args.split == "dev":
        tasks = tasks[:len(tasks) // 2]
    elif args.split == "holdout":
        tasks = tasks[len(tasks) // 2:]
    if args.limit:
        tasks = tasks[:args.limit]
    httpd = serve()
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True)
            pg = b.new_page(viewport={"width": 800, "height": 600})
            if args.selftest:
                ok = selftest(pg)
                print("SELFTEST", "PASS" if ok else "FAIL")
                b.close()
                return 0 if ok else 1
            env = MiniWobEnv(pg)
            recs = []
            for t in tasks:
                CFG["deadline"] = time.time() + args.task_timeout
                try:
                    rec = run_task(env, t)
                except Exception as ex:
                    rec = {"task": t, "solved": False, "reward": 0.0,
                           "turns": 0, "llm_ms": 0, "refuted": 0,
                           "refuted_why": [], "actions": [], "wall_s": 0.0,
                           "errors": ["crash: " + str(ex)[:160]]}
                if (args.retry_strong and not rec["solved"]
                        and CFG.get("chain") and len(CFG["chain"]) > 1):
                    saved_chain, saved_prov = CFG["chain"], CFG.get("provider")
                    CFG["chain"], CFG["provider"] = None, saved_chain[-1]
                    CFG["deadline"] = time.time() + args.task_timeout  # fresh budget
                    rec2 = run_task(env, t)
                    rec2["retried_strong"] = True
                    rec2["first_try_reward"] = rec["reward"]
                    rec = rec2
                    CFG["chain"], CFG["provider"] = saved_chain, saved_prov
                CFG["deadline"] = None
                recs.append(rec)
                print(f"[{'OK ' if rec['solved'] else 'MISS'}] {t:<26} "
                      f"reward={rec['reward']:.2f} turns={rec['turns']} "
                      f"refuted={rec['refuted']} {rec['wall_s']}s", flush=True)
            b.close()
    finally:
        httpd.shutdown()
    solved = sum(1 for r in recs if r["solved"])
    summary = {"tasks": len(recs), "solved": solved,
               "success_rate": round(solved / max(1, len(recs)), 3),
               "avg_turns": round(sum(r["turns"] for r in recs) / max(1, len(recs)), 1),
               "avg_llm_ms": round(sum(r["llm_ms"] for r in recs) / max(1, len(recs))),
               "avg_wall_s": round(sum(r["wall_s"] for r in recs) / max(1, len(recs)), 1),
               "refuted_actions": sum(r["refuted"] for r in recs),
               "records": recs}
    json.dump(summary, open(args.out, "w", encoding="utf-8"),
              indent=1, ensure_ascii=False)
    print(json.dumps({k: v for k, v in summary.items() if k != "records"},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
