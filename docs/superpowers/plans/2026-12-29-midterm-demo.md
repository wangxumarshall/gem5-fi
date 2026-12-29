# Midterm Demo System Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a terminal-only midterm inspection demo system (catalog, unified telemetry, propagation path, SDC classifier, CLI, real IEX/IDU/MMU SDC + Masked/Detected cases) on top of the existing `CHAOS/gem5/midterm` framework without modifying gem5 C++ sources.

**Architecture:** New `CHAOS/gem5/midterm/demo/` package. Catalog is generated from source-derived definitions (13 units / 80 models). Per-unit adapters normalize raw run directories into `manifest.json`, `telemetry.json`, `events.jsonl`, `propagation.json`, `comparison.json`, `verdict.json`, `summary.csv`. A runner invokes existing `midterm/run.py` for baseline/control/inject. CLI renders Chinese terminal views; `showcase` replays saved real results or runs live.

**Tech Stack:** Python 3 stdlib only, existing `midterm/run.py`, `midterm/smoke.py` validators, ARM AArch64 gcc for workloads, existing `gem5.opt` (SHA256 88bbe87e...).

**Spec:** user prompt (midterm demo requirements, sections 五–十八).

- [ ] T1 Catalog: `demo/catalog/definitions.py` + builder -> `MODEL_CATALOG.json/.csv`, `MODEL_COVERAGE.csv`, 13 units / 80 models, status fields.
- [ ] T2 Workloads: `demo/workloads/iex_demo.S`, `idu_demo.S`, `mmu_demo.S`; host reference implementations; compile check.
- [ ] T3 Adapters + telemetry: parse all 13 unit trace formats + selection/config/stats/logs into unified structures with provenance (file, line/event id).
- [ ] T4 Propagation: causal chain builder with DIRECT/CORRELATED/INFERRED/MISSING levels, masked/squash/retry handling.
- [ ] T5 Classifier: NOT_INJECTED/MASKED/SDC/DETECTED/CRASH/HANG/SIMULATOR_ERROR/INCONCLUSIVE with explicit priority/conflict rules.
- [ ] T6 Runner + cases: baseline/control/inject orchestration, ordinal calibration, unique run dirs, 3 SDC cases (IEX/IDU/MMU) + IDU masked + MMU masked + MMU detected; 3x repeats for SDC.
- [ ] T7 CLI `demo.py`: overview/units/models/model/cases/smoke-all/run/telemetry/propagation/compare/verdict/results/run-all/analyze/showcase.
- [ ] T8 Tests: existing 58 + 30 offline revalidation, new demo unit/negative tests, full regression.
- [ ] T9 Deliverables: docs, CSV/JSON artifacts, patches, SHA256SUMS, DEMO_OUTPUT.txt, REVIEW_FOR_CODEX.md in `deliverables_midterm_demo/`.

## Verification (each task)
- Real commands only; quote actual output. No fabricating results.
- Do not modify existing raw experiment directories; derived data goes to new dirs.
- Do not push to GitHub.
