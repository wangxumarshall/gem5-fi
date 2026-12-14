# RNU reproduction guide (verified commands)

Run from the repository root.

```bash
./scripts/setup.sh
./scripts/build.sh                      # gem5 + 20 ELFs (or --workloads-only)
./scripts/run_prescan.sh                # 20 scans -> rnu/runs/prescan/timing_plan.tsv
./scripts/run_control.sh                # 20 controls
./scripts/run_fault.sh                  # 60 faults
python3 scripts/validate_results.py
```

One-shot:

```bash
./scripts/run_all.sh
```

A single sample:

```bash
rnu/scripts/run_one.sh M001 C01 fault 2 RNU-M001-W5X3-C01-T01
rnu/scripts/run_one.sh M001 C01 control 0 CTRL-M001-C01
rnu/scripts/run_one.sh M001 C01 count 0 SCAN-M001-C01
```

Outputs are under `rnu/runs/` (ignored by Git). `validate_results.py` exits non-zero on
any semantic difference from the frozen oracle, any CSV/EventID failure, any missing
fault activation, or any M003/M004 mechanics failure.

The clean-build verification performed for this branch is recorded in
`../validation/` and in the closure delivery report.
