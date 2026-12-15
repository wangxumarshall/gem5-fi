# ISU 5x3 Execution Status

This report contains objective execution status only. It does not infer or fill in a propagation chain that is not present in the raw trace.

## Environment and identity

- Project: `/home/sdc/gem5-fi-ISU`
- Git commit at report time: `a451fb5172a4931a442cd43d54d73e47c3a5393a`
- Base source commit: `226778cf7d71e5cd47c8153fe7ef4eeabf82b858`
- Platform: AArch64 little-endian gem5 O3 CPU, SE mode, single core / single thread
- gem5: 25.1.0.1, `chaos/gem5/build/ARM/gem5.opt`
- gem5 binary SHA256: `b8cac2f0c51bcae01d9365fa78f218722a24038409c455674667c0c5d63408c2`
- Original Excel SHA256: `1fa9d209ae13cf67bc9db720f17dc510805915f4300179b102d50a1c25256155`
- Seed policy: `N/A_DETERMINISTIC`; the formal modes use explicit event ordinals, no random event selection

## Run count

- Controls executed: **20 / 20**
- Fault candidates executed: **60 / 60**
- BLOCKED: **0**
- Each fault run had exactly one `fault_inject` event; each control run had `mutation_count=0`.

## Eligible-event pre-scan and timing map

| Model | Context | N (control) | T01 ordinal | T02 ordinal | T03 ordinal | Control oracle |
|---|---:|---:|---:|---:|---:|:---:|
| M001 | C01 | 1024 | 103 | 512 | 922 | PASS |
| M001 | C02 | 1025 | 103 | 513 | 923 | PASS |
| M001 | C03 | 1025 | 103 | 513 | 923 | PASS |
| M001 | C04 | 1025 | 103 | 513 | 923 | PASS |
| M001 | C05 | 619 | 62 | 310 | 558 | PASS |
| M002 | C01 | 1024 | 103 | 512 | 922 | PASS |
| M002 | C02 | 1024 | 103 | 512 | 922 | PASS |
| M002 | C03 | 1024 | 103 | 512 | 922 | PASS |
| M002 | C04 | 1024 | 103 | 512 | 922 | PASS |
| M002 | C05 | 588 | 59 | 294 | 530 | PASS |
| M003 | C01 | 1025 | 103 | 513 | 923 | PASS |
| M003 | C02 | 1025 | 103 | 513 | 923 | PASS |
| M003 | C03 | 1025 | 103 | 513 | 923 | PASS |
| M003 | C04 | 1025 | 103 | 513 | 923 | PASS |
| M003 | C05 | 622 | 63 | 311 | 560 | PASS |
| M004 | C01 | 5 | 1 | 3 | 5 | PASS |
| M004 | C02 | 5 | 1 | 3 | 5 | PASS |
| M004 | C03 | 7 | 1 | 4 | 7 | PASS |
| M004 | C04 | 10 | 1 | 5 | 9 | PASS |
| M004 | C05 | 119 | 12 | 60 | 108 | PASS |

The ordinals are `ceil(10/50/90% × N)`, computed independently for each Model×Context from its own fault-off control trace. No ordinal was substituted to force a run.

## Fault matrices and terminal classes

### M001

| Context | T01 | T02 | T03 |
|---|---|---|---|
| C01 | SDC<br>oracle=FAIL | SDC<br>oracle=FAIL | SDC<br>oracle=FAIL |
| C02 | SDC<br>oracle=FAIL | SDC<br>oracle=FAIL | SDC<br>oracle=FAIL |
| C03 | ACTIVATED_MASKED<br>oracle=PASS | ACTIVATED_MASKED<br>oracle=PASS | ACTIVATED_MASKED<br>oracle=PASS |
| C04 | SDC<br>oracle=FAIL | SDC<br>oracle=FAIL | SDC<br>oracle=FAIL |
| C05 | SDC<br>oracle=FAIL | SDC<br>oracle=FAIL | SDC<br>oracle=FAIL |

### M002

| Context | T01 | T02 | T03 |
|---|---|---|---|
| C01 | WAKE_DELAY_ONLY<br>oracle=PASS | WAKE_DELAY_ONLY<br>oracle=PASS | WAKE_DELAY_ONLY<br>oracle=PASS |
| C02 | WAKE_DELAY_ONLY<br>oracle=PASS | WAKE_DELAY_ONLY<br>oracle=PASS | WAKE_DELAY_ONLY<br>oracle=PASS |
| C03 | WAKE_DELAY_ONLY<br>oracle=PASS | WAKE_DELAY_ONLY<br>oracle=PASS | WAKE_DELAY_ONLY<br>oracle=PASS |
| C04 | WAKE_DELAY_ONLY<br>oracle=PASS | WAKE_DELAY_ONLY<br>oracle=PASS | WAKE_DELAY_ONLY<br>oracle=PASS |
| C05 | SQUASHED<br>oracle=PASS | WAKE_DELAY_ONLY<br>oracle=PASS | WAKE_DELAY_ONLY<br>oracle=PASS |

### M003

| Context | T01 | T02 | T03 |
|---|---|---|---|
| C01 | SELECT_SKIP_ONLY<br>oracle=PASS | SELECT_SKIP_ONLY<br>oracle=PASS | SELECT_SKIP_ONLY<br>oracle=PASS |
| C02 | SELECT_SKIP_ONLY<br>oracle=PASS | SELECT_SKIP_ONLY<br>oracle=PASS | SELECT_SKIP_ONLY<br>oracle=PASS |
| C03 | SELECT_SKIP_ONLY<br>oracle=PASS | SELECT_SKIP_ONLY<br>oracle=PASS | SELECT_SKIP_ONLY<br>oracle=PASS |
| C04 | SELECT_SKIP_ONLY<br>oracle=PASS | SELECT_SKIP_ONLY<br>oracle=PASS | SELECT_SKIP_ONLY<br>oracle=PASS |
| C05 | SELECT_SKIP_ONLY<br>oracle=PASS | SELECT_SKIP_ONLY<br>oracle=PASS | SELECT_SKIP_ONLY<br>oracle=PASS |

### M004

| Context | T01 | T02 | T03 |
|---|---|---|---|
| C01 | FU_ROUTE_ONLY<br>oracle=PASS | FU_ROUTE_ONLY<br>oracle=PASS | FU_ROUTE_ONLY<br>oracle=PASS |
| C02 | FU_ROUTE_ONLY<br>oracle=PASS | FU_ROUTE_ONLY<br>oracle=PASS | FU_ROUTE_ONLY<br>oracle=PASS |
| C03 | FU_ROUTE_ONLY<br>oracle=PASS | FU_ROUTE_ONLY<br>oracle=PASS | FU_ROUTE_ONLY<br>oracle=PASS |
| C04 | FU_ROUTE_ONLY<br>oracle=PASS | FU_ROUTE_ONLY<br>oracle=PASS | FU_ROUTE_ONLY<br>oracle=PASS |
| C05 | FU_ROUTE_ONLY<br>oracle=PASS | FU_ROUTE_ONLY<br>oracle=PASS | FU_ROUTE_ONLY<br>oracle=PASS |

## Terminal-class totals

| Terminal class | Count |
|---|---:|
| ACTIVATED_MASKED | 3 |
| FU_ROUTE_ONLY | 15 |
| SDC | 12 |
| SELECT_SKIP_ONLY | 15 |
| SQUASHED | 1 |
| WAKE_DELAY_ONLY | 14 |

## Model-specific hook / invariant observations

### M001 — INT_IQ_LOCAL_READY_EARLY

- Fault injections: **15**
- `S != P` observations: **15 / 15**
- `read_before_writeback=1`: **15 / 15**
- Target committed: **15 / 15**
- All fault traces contain `m001_s_p_compare` with both S and P, the operand-read tick, and the producer-writeback tick.

### M002 — SIMD_LOCAL_WAKE_DEFER_4

- Pending events created: **15**
- Released exactly once: **14**
- Cancelled on squash: **1**
- Dangling at exit: **0**
- `delay_cycles=4` recorded in every target event: **15 / 15**
- Release events occur at `due_tick` (0 extra ticks); cancellation events are explicitly tagged `wake_release_cancel`.

### M003 — LOAD_READY_CANDIDATE_SKIP_ONE

- Runs with exactly one skip: **15 / 15**
- Same DynInst seq reselected: **15 / 15**
- `queue_mutated=0`, `popped=0`, `erased=0`: **15 / 15**
- `issue_budget_consumed=0`, `fu_reserved=0`: **15 / 15**

### M004 — FU_INTALU_REQUEST_TO_INTMULT

- Fault injections: **15**
- Actual SharedIntAluMult grant (`actual_grant_is_shared=1`): **15 / 15**
- `op_latency=3`, `pipelined=1` at the Shared grant: **15 / 15**
- Each target has `fu_grant`, `m004_activation`, `fu_complete`, and `fu_free` events in the raw trace.
- Control target checks: the five M004 control traces show the target IntAlu request granted by FUPool index 0 (`FUList0`, ordinary IntALU).  Fault traces show FUPool index 1 (`FUList1`, SharedIntAluMult).
- `op_latency` is gem5 FUPool max latency for the requested class: IntAlu=2 (max of normal `opLat=1` and Shared `opLat=2`) and IntMult=3 (the Shared unit).  The exact per-unit opLat values are in each `config.ini`.

## Oracle validation

- Controls: **20 / 20** match the independent sequential oracle.
- Fault runs: **48 / 60** match the independent sequential oracle; the remaining **12** are M001 wrong-result runs, not oracle/simulator failures.
- The oracle is `scripts/isu_oracle.py`, a Python re-derivation of the workload algorithm, independent of the ELF and gem5.

## Trace completeness

- Runs with all required event types present: **60 / 60**
- Required event sets are model-specific; see `11_Reports/trace_completeness.csv`.

## Unresolved issues / evidence boundaries

- M004 eligible N is sparse (5, 5, 7, 10, 119) because the controlled FUPool has one normal IntALU and one SharedIntAluMult; every listed event passed the exact gate, but the timing percentiles collapse to small ordinals for C01–C04.
- M002 C05 T01 cancelled the pending release because the target consumer was squashed; C05 T02/T03 released. This is recorded as a real squash outcome, not a missing trace.
- M001 C03 has `S != P` and the target result is wrong, but the consumer result is overwritten before software-visible use; the terminal class is `ACTIVATED_MASKED` and the raw `m001_s_p_compare` retains the corrupted value.
- Raw JSONL traces are exhaustive for the observed run and are large; the reduced target-chain CSV files are convenience views, not replacements for the JSONL.
- No claim is made that the M004 FUPool is a physical ARM topology; it is a controlled gem5 configuration.

## Key paths

- `/home/sdc/gem5-fi-ISU/inputs/gem5-fi-ISU-Final-Paper-Experiment-Plan.xlsx`
- `/home/sdc/gem5-fi-ISU/results/ISU_5x3_Final/00_Manifest/Original_Experiment_Plan.xlsx`
- `/home/sdc/gem5-fi-ISU/results/ISU_5x3_Final/00_Manifest/Execution_Experiment_Plan.xlsx`
- `/home/sdc/gem5-fi-ISU/results/ISU_5x3_Final/04_Control_Baselines/controls_summary.json`
- `/home/sdc/gem5-fi-ISU/results/ISU_5x3_Final/06_Fault_Experiments/faults_summary.json`
- `/home/sdc/gem5-fi-ISU/results/ISU_5x3_Final/05_Eligible_Event_Prescan/eligible_events_all.csv`
- `/home/sdc/gem5-fi-ISU/results/ISU_5x3_Final/08_Producer_Consumer/m001_s_p_compare.csv`
- `/home/sdc/gem5-fi-ISU/results/ISU_5x3_Final/08_Producer_Consumer/m002_pending.csv`
- `/home/sdc/gem5-fi-ISU/results/ISU_5x3_Final/08_Producer_Consumer/m003_select_skip.csv`
- `/home/sdc/gem5-fi-ISU/results/ISU_5x3_Final/08_Producer_Consumer/m004_fu_route.csv`
- `/home/sdc/gem5-fi-ISU/results/ISU_5x3_Final/09_Oracle_Validation/oracle_validation.csv`
- `/home/sdc/gem5-fi-ISU/results/ISU_5x3_Final/11_Reports/terminal_classification.csv`
- `/home/sdc/gem5-fi-ISU/results/ISU_5x3_Final/11_Reports/trace_completeness.csv`
- `/home/sdc/gem5-fi-ISU/results/ISU_5x3_Final/07_Raw_Trace/TRACE_INDEX.csv`
- `/home/sdc/gem5-fi-ISU/configs/se/isu_5x3.py`
- `/home/sdc/gem5-fi-ISU/scripts/run_isu_5x3.py`
- `/home/sdc/gem5-fi-ISU/scripts/analyze_isu_5x3.py`
- `/home/sdc/gem5-fi-ISU/scripts/isu_oracle.py`
- `/home/sdc/gem5-fi-ISU/workloads/isu_5x3/src/w01.S`
- `/home/sdc/gem5-fi-ISU/workloads/isu_5x3/src/w02.S`
- `/home/sdc/gem5-fi-ISU/workloads/isu_5x3/src/w03.S`
- `/home/sdc/gem5-fi-ISU/workloads/isu_5x3/src/w04.S`

## Reproduction (summary)

```bash
cd /home/sdc/gem5-fi-ISU/CHAOS/gem5
PATH=/opt/python3.11/bin:$PATH PYTHON_CONFIG=/opt/python3.11/bin/python3-config \
  scons build/ARM/gem5.opt -j96
cd /home/sdc/gem5-fi-ISU
make -C workloads/isu_5x3 -j20
python3 scripts/run_isu_5x3.py all
python3 scripts/analyze_isu_5x3.py
```

The exact per-run command is stored in each run directory as `command.txt`; stdout/stderr, `stats.txt`, `config.ini`, `config.json`, and `iq_injections.log` are preserved next to every trace.
