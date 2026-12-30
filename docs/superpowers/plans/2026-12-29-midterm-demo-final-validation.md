# Midterm Demo Final Validation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix two final acceptance-logic defects — shared baseline/control configuration conflicts not propagating to the classifier, and missing middle repeat renumbering later injections — without changing gem5 C++ or weakening any existing check.

**Architecture:** Keep all changes in the Python demo analysis layer. `telemetry/consistency.py` remains the single source of phase/session config checks; `telemetry/analyze.py` maps real `inject-N` directories to phases by parsed directory identity instead of list position; `classifier/per_run.py` derives baseline/control trust and shared conflicts from the consistency report and aggregates real phase sets (planned/actual/missing/extra). Derived JSON/CSV and terminal reports read only these verdicts.

**Tech Stack:** Python 3.11 standard library (`unittest`), existing demo module under `CHAOS/gem5/midterm/demo`.

**Spec:** User task specification (2026-12-29 final validation, sections 4–13) + existing `docs/superpowers/plans/2026-12-29-midterm-demo-hardening.md`.

## Global Constraints

- Baseline commit `b5ac7dc6`, branch `feature/midterm-demo`; no GitHub push; no rewrite of existing commits.
- No gem5 C++ changes; no new fault models; no HTML/Web.
- All raw experiment directories under `demo_runs/` remain read-only; tests use temp copies.
- Do not lower acceptance standards; do not break 111 existing demo tests, 58 evidence tests, 30 regression cases.
- No hardcoding of case names, no special-casing expected results.
- Commit message must NOT end with `Co-Authored-By: Claude <noreply@anthropic.com>`.
- One patch (commit) per plan unit; verify with real command output before committing.

## Review Focus

- `control` selection model mutated (M001→M999) with/without evidence manifest → all dependent injects INCONCLUSIVE, session 0/3, FAIL.
- `inject-2` directory absent with historical no-manifest copy → inject-1 and inject-3 stay SDC (2/3), missing record for `inject-2`.
- `baseline` legal `unit=off` must remain accepted; `baseline`/`control` anomalies or injected events reject.
- Only `inject-2` own conflict must not affect inject-1/inject-3.
- Extra `inject-4` must never report `4/3`; missing/extra/illegal names must not crash analysis.

---

### Task 1: Reproduce the two final defects on derived copies

**Files:**
- Create: `CHAOS/gem5/midterm/demo/tests/reproduce_final_defects.py`
- Deliverable: `deliverables_midterm_demo_final_validation/BEFORE_AFTER_RESULTS.csv` (before rows captured now)

**Interfaces:**
- Produces: script prints/writes for each defect: `tid,desc,classification,sdc_ratio,full_repeat_validation,config_consistent`.

- [x] **Step 1:** Write repro script using `shutil.copytree` from `latest_session`, drop `evidence_manifest.json`, mutate `control/selection.json` model → `M999` (case A), delete `inject-2` dir (case B), reanalyze with `analyze_session`, read `session_verdict.json`, `config_consistency.json`.
- [x] **Step 2:** Run on `b5ac7dc6` baseline and verify it reproduces: A → config_consistent false yet SDC 3/3 PASS; B → inject-3 INCONCLUSIVE, ratio 1/3.
- [x] **Step 3:** Save before-fix output; commit `test: reproduce shared config and missing repeat defects`.

### Task 2: Propagate baseline and control configuration conflicts

**Files:**
- Modify: `telemetry/consistency.py` (`check_phase`: simulator anomalies for baseline/control; `check_session`: target config identical across phases)
- Modify: `classifier/per_run.py` (`_shared_trust`, `classify_phase`, `aggregate_session`)
- Modify: `telemetry/analyze.py` (session verdict already emitted; pass shared info via consistency)

**Interfaces:**
- Produces: `classify_phase` rejects when baseline/control phase checks or session checks have `ok is False`; `aggregate_session` returns `shared` dict {baseline_trust, control_trust, config_consistency, conflicts (phase/field/expected/actual)}; `repeat_stats` adds `missing_repeats`, `extra_repeats`, `started_repeats`.
- Baseline/control own conflicts affect every inject; inject-N own conflict affects only inject-N.

- [x] **Step 1:** Add failing tests (A01/A02/A08–A17 in new test file) — verify fail.
- [x] **Step 2:** Implement shared trust propagation and session fields.
- [x] **Step 3:** Run tests and repro A: expect injects INCONCLUSIVE, sdc_count 0, 0/3, full FAIL, config_consistent false; verify real IEX/IDU/MMU still 3/3 PASS.
- [x] **Step 4:** Commit `fix: propagate baseline and control configuration conflicts`.

### Task 3: Preserve real repeat identifiers and log associations

**Files:**
- Modify: `telemetry/analyze.py` (`analyze_session` phase mapping: parse directory basename `inject-(\d+)`, numeric sort, explicit dirs mapping support, duplicate/illegal/extra reporting, log lookup by real phase name; prior manifest phase/run_dir check)
- Modify: `classifier/per_run.py` (`aggregate_session` accepts phase records; missing planned set = planned − actual; extra phases recorded INCONCLUSIVE; stats; sdc ratio over planned phases only)
- Modify: `telemetry/consistency.py` (phase log presence check; prior manifest phase mapping conflict check)

**Interfaces:**
- `analyze_session` builds `inject_phases` from real IDs; missing planned phases get records with `phase="inject-N"`, `present=False`, `expected_index=N`, `classification="INCONCLUSIVE"`, `reason="missing planned repeat"`.
- `repeat_stats` keys: planned_repeats, started_repeats (int or "UNKNOWN"), executed_repeats, completed_repeats, missing_repeats (list/ count), extra_repeats (count/list), valid_experiments, invalid_experiments, sdc_count, sdc_ratio_planned (only planned phases), sdc_to_planned, sdc_to_valid, full_repeat_validation, complete_repeats.

- [x] **Step 1:** Add failing tests B01–B22 — verify B02 gives 1/3 before fix.
- [x] **Step 2:** Implement real phase mapping and missing/extra handling.
- [x] **Step 3:** Verify repro B: inject-1 SDC, inject-2 INCONCLUSIVE missing, inject-3 SDC, 2/3, session INCONCLUSIVE, full FAIL; verify A still fixed and D01–D10 pass.
- [x] **Step 4:** Commit `fix: preserve real repeat identifiers and log associations`.

### Task 4: Final regression and output consistency tests

**Files:**
- Create: `tests/test_final_validation.py` (A01–A18, B01–B22, D01–D10 checks; reuse C group existing tests)
- Modify: `reports/text.py` (`render_repeats` shared trust rows, missing repeats, actual completed, per-phase real index; `render_verdict`/`render_consistency` show conflict phase/field/expected/actual)
- Modify: `tests/export_demo_negatives.py` only if needed for backward-compatible outputs.

- [x] **Step 1:** Write tests for D01–D10 consistency between repeat_verdicts.json, repeat_results.csv, session_verdict.json, verdict.json, summary.csv, terminal output.
- [x] **Step 2:** Update text rendering to show baseline/control trust, config consistency, names, missing repeats, real phase indices; add `render_showcase_summary` lines.
- [x] **Step 3:** Run full test suite (existing 111 + new), repro scripts, export_demo_negatives, history regressions.
- [x] **Step 4:** Commit `test: add final regression and output consistency checks`.

### Task 5: Re-analyze official sessions, re-run real simulation, finalize deliverables

**Files:**
- Create: `deliverables_midterm_demo_final_validation/*` (20 required files)
- Create: `docs/superpowers/plans/...` checkboxes updated

- [x] **Step 1:** Re-analyze 6 official case sessions into separate derived dirs (never overwrite originals).
- [x] **Step 2:** Re-run real gem5: 3 SDC cases ×3 repeats, 2 masked, 1 detected, 13-unit smoke in unique new run dirs.
- [x] **Step 3:** Run showcase, save DEMO_OUTPUT.txt; generate CSV/MD deliverables, patches, SHA256SUMS.
- [x] **Step 4:** Commit docs; confirm worktree clean; no push.

## Verification per unit

```
cd repo/CHAOS/gem5/midterm/demo
python3 -m unittest discover -s tests
python3 tests/reproduce_final_defects.py
python3 tests/reproduce_hardening_defects.py
python3 tests/export_demo_negatives.py
cd ../.. && python3 -B midterm/test_evidence_validation.py --source /home/sdc/gem5-fi-midterm-fix-20261228/regression/full-1
python3 -B midterm/validate_regression.py /home/sdc/gem5-fi-midterm-fix-20261228/regression/full-1
python3 demo.py --no-color showcase --case idu
```
