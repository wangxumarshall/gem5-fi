# gem5-fi RNU — Rename Unit fault injection (reproducible branch)

This repository is the minimal, reproducible RNU fault-injection implementation used
for the formal Clean Start experiment. It contains the gem5 source at the frozen
baseline, the four RNU fault models, five execution contexts, three dynamic timing
selectors, workloads, scripts, oracles and validation.

## 1. What this project studies

Microarchitectural fault propagation from the Rename Unit (RNU) to software. Four
fault models are injected deterministically during rename, and every fault-bearing
instruction is followed from RNU state → physical-register version → consumer read →
execute → writeback → commit/squash → application output.

## 2. gem5 version

* Baseline commit: `52c29ca7794821e0c1a8e72930e1c39e75e47182`
  (parent `c1aa42f28f0d960f6cc1f25e6c7ebabf56dbecc7`, tree
  `ed4d3f67b25a5674d2dde1fc032ddd9cbb1f1c88`).
* gem5 version: 25.1.0.1, ARM build, `build/ARM/gem5.opt`.
* Host used: aarch64 Linux; SE mode, BaseO3CPU, 1 core / 1 thread, 4-wide, ROB 128,
  int phys 128, 2.6 GHz.
* The workbook commit `226778cf…` is unrecoverable; this branch is based on the shared
  IEX/CACHE tip `52c29ca7`. No equivalence is claimed. See `rnu/docs/`.

## 3. Four fault models

| Model | Hook | Fault |
|---|---|---|
| M001 | `Rename::renameSrcRegs` completion | swap the target DynInst's two source physical tags |
| M002 | producer destination rename → next instruction | front RAT[X11] transiently points to X19's Palt |
| M003 | `Rename::removeFromHistory` | delay one safe Pold release by 8 O3 cycles |
| M004 | `Rename::doSquash` | omit one X11 history entry's restore and paired free |

Implementation: `src/cpu/o3/rnu_fi.{hh,cc}`; hooks listed in
`rnu/docs/RNU_Final_Source_Audit.md`.

## 4. Five contexts

C01 Baseline · C02 Activation Variation · C03 Limited Dependency ·
C04 Extended Dependency · C05 Control & Speculation.
Workloads: `rnu/workloads/src/*.S` (20 = 4 models × 5 contexts).

## 5. Three timings

For each Model×Context, a fault-off scan enumerates eligible dynamic events (N).
T01=ceil(0.1N), T02=ceil(0.5N), T03=ceil(0.9N). The injector is gated by this ordinal;
no cycle-based or random selection is used.

## 6. Dependencies

`scons`, Python 3, `nm`, GNU `timeout`, and an AArch64 GCC
(`aarch64-openEuler-linux-gcc`) with `-nostdlib -static`. Run:

```bash
./scripts/setup.sh
```

## 7. Build gem5

```bash
./scripts/build.sh
# or, after gem5 is built:
./scripts/build.sh --workloads-only
```

`build.sh` runs `scons build/ARM/gem5.opt -j32` at the repository root, then builds the
20 workload ELFs into `rnu/workloads/elf/`.

## 8–12. Run experiments

```bash
# 20 pre-scans -> rnu/runs/prescan/timing_plan.tsv
./scripts/run_prescan.sh

# 20 controls
./scripts/run_control.sh

# 60 faults
./scripts/run_fault.sh

# or all of the above + classification + validation
./scripts/run_all.sh
```

Every run stores `stdout.txt`, `stderr.txt`, `config.ini`, `config.json`, `stats.txt`
and a raw CSV trace under `rnu/runs/`.

## 13. Validate

```bash
python3 scripts/validate_results.py
```

It checks: CSV width and EventID/ParentEventID invariants; 60/20/20 counts; all faults
applied; no zero-owner injection; timing-plan equality; M003 8-cycle/one-addReg;
M004 ready/suppress; and per-sample semantic equality with the frozen Clean Start
oracle (`rnu/oracles/clean_start_analysis.tsv`). Exit code 1 on any semantic mismatch.

## 14. Expected outputs

* `rnu/runs/analysis.tsv` — per-fault terminal/oracle table.
* `rnu/runs/prescan/timing_plan.tsv` — N and T01/T02/T03.
* `rnu/runs/traces/` — 108 raw traces (60 fault, 20 control, 20 scan; 8 pilot traces
  are archived outside the repository).
* `rnu/validation/reproduction_validation.tsv`.

Reference terminal distribution: 28 SDC, 9 ACTIVATED_MASKED, 8 SQUASHED,
15 RELEASE_DELAY_ONLY. These are reference results, not forced targets.

## 15. Raw experimental evidence and documents

The full raw evidence (samples, traces, historical packages) is archived on the server
outside this repository:

* `/home/sdc/RNU_Final_Closure_Backup/project_precleanup/`
* `/home/sdc/gem5-fi-RNU/RNU_Formal_Final_Delivery/` (1,026-file formal delivery)
* `/home/sdc/gem5-fi-RNU/RNU_Final_Propagation_Experiment_Package_Clean_Start.zip`

The researcher-accepted M001–M004 propagation documents and the RNU unit summary are
**not present on this server**; they are not fabricated here. The available source
audit, methodology, change report and reproduction guide are in `rnu/docs/`.
