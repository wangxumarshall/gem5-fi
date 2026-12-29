# Midterm Demo System Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a terminal-only midterm inspection demo system (catalog, unified telemetry, propagation path, SDC classifier, CLI, real IEX/IDU/MMU SDC + Masked/Detected cases) on top of the existing `CHAOS/gem5/midterm` framework without modifying gem5 C++ sources.

**Architecture:** New `CHAOS/gem5/midterm/demo/` package. Catalog is generated from source-derived definitions (13 units / 80 models). Per-unit adapters normalize raw run directories into `manifest.json`, `telemetry.json`, `events.jsonl`, `propagation.json`, `comparison.json`, `verdict.json`, `summary.csv`. A runner invokes existing `midterm/run.py` for baseline/control/inject. CLI renders Chinese terminal views; `showcase` replays saved real results or runs live.

**Tech Stack:** Python 3 stdlib only, existing `midterm/run.py`, `midterm/smoke.py` validators, ARM AArch64 gcc for workloads, existing `gem5.opt` (SHA256 88bbe87e...).

**Spec:** user prompt (midterm demo requirements, sections 五–十八).

- [x] T1 Catalog: `demo/catalog/definitions.py` + builder -> `MODEL_CATALOG.json/.csv`, `MODEL_COVERAGE.csv`, 13 units / 80 models, status fields.
- [x] T2 Workloads: `demo/workloads/iex_demo.S`, `idu_demo.S`, `mmu_demo.S`; host reference implementations; compile check.
- [x] T3 Adapters + telemetry: parse all 13 unit trace formats + selection/config/stats/logs into unified structures with provenance (file, line/event id).
- [x] T4 Propagation: causal chain builder with DIRECT/CORRELATED/INFERRED/MISSING levels, masked/squash/retry handling.
- [x] T5 Classifier: NOT_INJECTED/MASKED/SDC/DETECTED/CRASH/HANG/SIMULATOR_ERROR/INCONCLUSIVE with explicit priority/conflict rules.
- [x] T6 Runner + cases: baseline/control/inject orchestration, ordinal calibration, unique run dirs, 3 SDC cases (IEX/IDU/MMU) + IDU masked + MMU masked + MMU detected; 3x repeats for SDC.
- [x] T7 CLI `demo.py`: overview/units/models/model/cases/smoke-all/run/telemetry/propagation/compare/verdict/results/run-all/analyze/showcase.
- [x] T8 Tests: existing 58 + 30 offline revalidation, new demo unit/negative tests, full regression.
- [x] T9 Deliverables: docs, CSV/JSON artifacts, patches, SHA256SUMS, DEMO_OUTPUT.txt, REVIEW_FOR_CODEX.md in `deliverables_midterm_demo/`.

## Verification (each task)
- Real commands only; quote actual output. No fabricating results.
- Do not modify existing raw experiment directories; derived data goes to new dirs.
- Do not push to GitHub.

## Execution record (2026-12-29)

- Code commits: 3a0e9108 (plan), 65d369d8 (catalog), 3e3e5da5 (workloads),
  a4a96595 (adapters/telemetry/propagation/classifier), d1757638
  (runner/CLI/reports), f90105ae (tests).
- Existing validation: `test_evidence_validation.py` 58/58 conform;
  `validate_regression.py regression/full-1` 30/30 PASS.
- `demo.py smoke-all`: 28/28 runs completed=True verified=True
  (13 units control 0 / inject 1), evidence dir `demo_runs/smoke/20261229-100856`.
- `demo.py run-all`: 6 cases -> iex/idu/mmu SDC (3/3 repeats each),
  idu-masked MASKED, mmu-masked MASKED, mmu-detected DETECTED.
- Demo unit tests: `python3 -m unittest` 59 tests OK (27 classifier/catalog,
  26 integration mutation, 6 adapter).
- Demo negative export: 22/22 conform (merged with 58 historical -> 80 rows).
- No gem5 C++ changes, no rebuild; gem5.opt SHA256
  88bbe87e41148324af09a1be3906339008bca1099bee98d42418f287d6fd8720.
- Not pushed to GitHub.
