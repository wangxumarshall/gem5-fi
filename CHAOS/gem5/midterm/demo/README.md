# midterm demo system

Terminal-only demonstration of the gem5 ARM O3 microarchitectural fault
injection platform (13 units, 80 fault models) built on top of
`CHAOS/gem5/midterm` (`run.py`, `se.py`, `mmu_fs.py`, `probe.S`, `mmu.S`).
No gem5 C++ source was modified.

## Quick start

```bash
cd CHAOS/gem5/midterm/demo
python3 demo.py overview
python3 demo.py units
python3 demo.py models --unit IDU
python3 demo.py model --unit IDU --model M001
python3 demo.py cases
python3 demo.py run --case iex        # real gem5 baseline/control/inject
python3 demo.py telemetry --case iex
python3 demo.py propagation --case iex
python3 demo.py compare --case iex
python3 demo.py verdict --case iex
python3 demo.py results
python3 demo.py run-all               # all 6 cases (3 repeats for SDC)
python3 demo.py analyze --run-dir <raw run dir>
python3 demo.py showcase --case idu   # replay saved real results
python3 demo.py showcase --case idu --live --pause  # live simulations
python3 demo.py --no-color showcase --save DEMO_OUTPUT.txt
python3 demo.py smoke-all             # 13-unit real regression via smoke.py
```

Results (raw run dirs, derived `manifest.json`, `telemetry.json`,
`events.jsonl`, `propagation.json`, `comparison.json`, `verdict.json`,
`summary.csv`) are written outside the git tree to
`/home/sdc/gem5-fi-midterm-fix-20261228/demo_runs` (override with
`MIDTERM_DEMO_RUNS`).

## Layout

- `demo.py` — CLI entry point
- `catalog/` — source-derived catalog (13 units / 80 models), CSV export
- `workloads/` — new deterministic workloads `iex_demo.S`, `idu_demo.S`,
  `mmu_demo.S` (original `probe.S` / `mmu.S` kept in `midterm/`)
- `adapters/` — raw trace parsers and per-unit causal chain builders
- `telemetry/` — unified event normalization, comparison, artifact writers
- `propagation/` — chain step levels (DIRECT/CORRELATED/INFERRED/MISSING)
- `classifier/` — rule-based SDC classifier
- `runner.py` — baseline/control/inject orchestration, ordinal calibration
- `reports/` — Chinese terminal tables and timelines
- `tests/` — unit and mutation-based negative tests (`python3 -m unittest`)

## Tests

```bash
cd CHAOS/gem5/midterm/demo/tests
python3 -m unittest -v
```
