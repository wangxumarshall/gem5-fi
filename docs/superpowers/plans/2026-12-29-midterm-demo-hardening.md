# Midterm demo hardening — repeat / config consistency / numeric propagation

Baseline: `871e7ac2` on `feature/midterm-demo`. No gem5 C++ changes.

## Units (one commit each)

- [x] **U1 test: reproduce repeat/config/numeric validation defects**
  - `tests/reproduce_hardening_defects.py` reproduces A02/A04/A05/B01/C01
    on derived copies (all currently `SDC`).
  - Keep before-fix results in `deliverables_midterm_demo_hardening/BEFORE_AFTER_RESULTS.csv`.
- [x] **U2 fix: validate every injection independently**
  - New `classifier/per_run.py`: per-inject classification (NOT_INJECTED,
    MASKED, SDC, DETECTED, CRASH, HANG, SIMULATOR_ERROR, INCONCLUSIVE) using
    only that phase's snapshot/chain/numeric checks + shared baseline/control.
  - Session verdict aggregates per-run verdicts (all SDC → SDC; mixed →
    INCONCLUSIVE; all MASKED → MASKED; etc.), `repeat_verdicts.json`,
    `repeat_results.csv`, `session_verdict.json` with reproduction rates.
- [x] **U3 fix: enforce configuration and evidence consistency**
  - New `telemetry/consistency.py`: selection.json/phase/env/objects/unit/
    model/PC/ordinal/workload-shas/gem5-sha/config.ini diff allowlist;
    `config_consistency.json`, `evidence_integrity.json`.
  - Runner writes `evidence_manifest.json` (sha256 of raw evidence) at run
    end; reanalysis verifies existing manifest (B12).
- [x] **U4 fix: verify workload-specific numerical propagation**
  - New `telemetry/numeric.py`: IEX/IDU/MMU independent numeric derivation
    from workload semantics + trace values → `numeric_verification.json`,
    `causality_checks.json`; evidence levels DIRECT/CORRELATED/INFERRED/MISSING.
  - Update `adapters/chains.py` so final-output vs intermediate link is not
    automatically DIRECT when only workload semantics connect them.
- [x] **U5 feat: report per-run verdicts and reproduction rates**
  - `reports/text.py`: numeric propagation panel, per-repeat table, session
    statistics distinguishing modes/cases/baseline/control/injection attempts.
  - `demo.py`: `repeats`, `numeric`, `consistency` commands.
- [x] **U6 test: complete regression and validation coverage**
  - New `tests/test_hardening.py` (A01–A12, B01–B15, C01–C15, D01–D10),
    manifest-aware semantic tests reseal evidence manifest; integrity test
    mutates without resealing.
- [x] **U7 docs: update midterm demonstration and review materials**
  - Re-run 6 cases + 13-unit smoke on fixed code, new deliverables dir
    `deliverables_midterm_demo_hardening/`, patches, final commits.

## Verification per unit

```
cd repo/CHAOS/gem5/midterm/demo
python3 -m unittest discover -s tests       # old 59 + new
python3 tests/reproduce_hardening_defects.py
python3 demo.py --no-color run-all ; python3 demo.py --no-color results
python3 demo.py --no-color smoke-all
cd ../../ && python3 -B midterm/test_evidence_validation.py --source .../regression/full-1
python3 -B midterm/validate_regression.py .../regression/full-1
```
