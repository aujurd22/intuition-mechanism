# Unregistered work: P289–P312

**Status: not pre-registered.** These experiment IDs exist only as commits. They
were run on 2026-10-27/28 and committed directly, without the "write the
prediction before the run" step that `docs/RESEARCH_PLAN.md` §1 requires. Section
8.1 of the ledger declares them non-pre-registered; this file exists so that an
outside reader can actually find them by ID and check their artifacts.

Two work blocks:

- **P290–P303 — MiniWoB++ / FastUse iteration.** One harness
  (`p291_miniwob.py`) driven through successive capability patches (drag,
  keyboard, click fallbacks, latency, backend swap). Most of these IDs are
  patches to that one file, not new artifacts.
- **P304–P312 — OSWorld driver.** `p304_osworld.py` + `p305_osworld_eval.py` +
  `p310_osworld_setup.py`, ending at a network reality check that confirms the
  guest VM has no internet.

| ID | Commit | What it did | Primary artifacts |
|---|---|---|---|
| P289 | (no own commit; landed in `0d5cb1a`) | borrowed-domain probe | `p289_borrowed.py` |
| P290 | `0d5cb1a` | subgoal verification by machine-checkable spec instead of body-text match | `p290_spec.py`, `p290_loop_test.py`, `p290_spec_e2e.py`, `fastuse/fastuse.py` |
| P291 | `342ffe6` | MiniWoB++ harness + first measured baseline (9/24 → 15/24) | `p291_miniwob.py`, `p291_miniwob_report4.json` |
| P291 v3 | `900daa7` | scroll/hover, container-aware click_text, native click, cloud backend | `p291_miniwob.py`, `p291_ark2*.json`, `p291_miniwob_report8.json` |
| P292 | `1c15e1a` | background Windows control via UIA (no cursor theft) | `p292_win_uia.py`, `tools/uia_fixture.ps1` |
| P292 | `aa9321c` | scope window lookup by pid | `p292_win_uia.py` |
| P293 | `dda97ec` | latency: batching, reflex tier, local→cloud cascade, deadlines | `p291_cascade*.json` |
| P294 | `7ee22ca` | generic structural observation (rows/scroll) + JS-widget fill + holdout split | `p291_miniwob.py`, `p291_holdout.json`, `p291_final2.json` |
| P295 | `8ffb41f` | typeahead/autocomplete resolution after fill | `p291_miniwob.py` |
| P296 | `10b0d54` | cloud backend → doubao-seed-2.1-lite, thinking disabled | `p291_cascade_doubao.json` |
| P297 | `757eaca` | icon accessible-name extraction + overlay-aware observation | `p291_miniwob.py` |
| P298 | `7181808` | legacy/stale page primitives | `p298_legacy.py` |
| P299 | `4ae88ba` | drag action + SVG / anonymous-draggable observation | `p291_miniwob.py` |
| P300 | `eb14148` | HTML5 drag path, `[primary]` markers, coordinate clicks | `p291_miniwob.py` |
| P301 | `23a8e8a` | mouse-sequence click fallback + email-widget diagnostic | `p291_miniwob.py` |
| P302 | `54c77b8` | ancestor-level click fallback | `p291_miniwob.py` |
| P303 | `374dff5` | keyboard action for menu/dropdown/dialog widgets | `p291_miniwob.py` |
| P304 | `2515704` | OSWorld driver for FastUse (a11y tree, no vision) | `p304_osworld.py` |
| P305 | `4ca1b80` | OSWorld driver v2: compressed a11y tree, program-state shell, feedback loop | `p304_osworld.py` |
| P306 | `dd34b17` | OSWorld driver: planner, app launch, sudo, evaluator robustness | `p304_osworld.py` |
| P307 | `b9bca06` | fly-vision front-end measured — negative result | `p307_flyvision*.py`, `p307_flyvision*.json` |
| P308 | `fb45536` | frame-diff audit / px-gate + cross-product comparison | `p291_miniwob.py`, `_g_off.json`, `_g_on.json` |
| P309 | `6845999` | OSWorld evaluator bridge (real getters/metrics, no DesktopEnv) | `p305_osworld_eval.py` |
| P310 | `de0dbf9` | OSWorld task setup + first scored run | `p310_osworld_setup.py`, `p305_osworld_eval.py` |
| P311 | `33fc92e` | task assets reach the guest (VM has no internet) | `p310_osworld_setup.py` |
| P312 | `918204a` | OSWorld network reality check + setup readiness | `p304_osworld.py`, `p310_osworld_setup.py` |

## What this means for citation

- **Do not cite any of these as a confirmed or pre-registered result.** The
  predictions were not fixed before the runs, so every verdict in these commits
  is exploratory by construction.
- **Do cite the commit hash when referring to them**, the same rule the ledger
  uses for ID collisions (§ Registry integrity, citation rule).
- Two of them did produce an externally useful negative result and are worth
  reading anyway: P307 (fly-vision front-end, measured — negative) and P312
  (the guest VM has no internet, which invalidates any benchmark number that
  assumes downloads inside the VM).

## To restore pre-registered status

Add a row to the section-1 table of `docs/RESEARCH_PLAN.md` for that ID, carrying
the prediction that was actually fixed before the run — not the one the result
made obvious afterwards. For P290–P303 that is hard (they were patches to one
harness); the honest alternative is to leave them here and cite by commit.
