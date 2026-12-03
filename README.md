# ROB Unit Fault-Injection Framework (gem5)

Re-order buffer (ROB) / commit unit fault-injection experiments on gem5's ARM
O3CPU, covering five frozen fault models across a 5×5×3 matrix (5 contexts ×
5 models × 3 dynamic injection timings), 75 formal Fault samples + 25 paired
Control baselines.

- Authoritative experiment plan: `inputs/gem5-fi-ROB-Final-Paper-Experiment-Plan.xlsx`
- Authoritative result summary: **27 SDC, 48 ACTIVATED_MASKED, 0 Crash, 0 Hang**
  (see `validation/`)

---

## 1. Research goal

Quantify how a single fault at the ROB/commit unit propagates across the
out-of-order pipeline (rename map, software-visible exception path, fetch
redirect, and squash boundary) to an application-level observable outcome —
SDC, masked, crash or hang — with per-node dynamic evidence.

## 2. Five fault models

| Model | Mechanism | Injection site | Contexts differ by |
|---|---|---|---|
| M001 | Completion-flag bounded delay (+8 cycles) | `Commit::markCompletedInsts` setCanCommit | operand form / direct consumer |
| M002 | Committed physical-reg tag substitution (publish X19's Palt for MOV X0) | `Commit::commitHead` commit-map update | overwrite / dependency chain |
| M003 | Commit-side BRK pending-fault suppression | `Commit::commitHead` SoftwareBreakpoint gate | imm16/cookie, overwrite, dual consumer, branch landing |
| M004 | Recovery PC substitution (full PCState with NPC) | Commit branch-recovery PC publish | branch condition, extra wrong-path, redirect overwrite |
| M005 | Squash boundary extended to child (`cutoff = branch.seq+1`) | Commit recovery cutoff broadcast | branch condition, overwrite, dependency, enlarged wrong-path |

## 3. Five contexts (C01–C05)

- **C01** — reference activation (baseline).
- **C02** — activation / branch-condition variation (`b.ne` vs C01 `b.eq`; M003 changes imm16).
- **C03** — finite dependency / overwrite (a correct-path instruction overwrites the
  corrupted state before the Oracle reads it → masked).
- **C04** — extended dependency / multi-consumer (dependency chain consumers).
- **C05** — control / speculation / recovery boundary (enlarged wrong-path window +
  subsequent control branch).

## 4. Three timings (T01/T02/T03)

Per (model, context), a fault-free **prescan** counts eligible dynamic events N.
The ordinal of the single injected event is:

```
T01 = ceil(0.10 × N)
T02 = ceil(0.50 × N)
T03 = ceil(0.90 × N)
```

Three ordinals must be distinct; N ≥ 3. Each Fault run activates exactly one
target event; Control runs the identical workload/ELF/config/ROI with injection
disabled (`--count_only`).

## 5. Environment requirements

- OS: Linux (aarch64 tested on 0202 server).
- **Python 3.11** (gem5's SE standard-library configs use PEP 604 `str | Path`,
  which crashes on Python 3.8/3.9). Config: `/opt/python3.11/bin/python3.11-config`
  (adjust path if different).
- `scons` (for the Python used by the build), `g++`, `gcc` (native aarch64 for
  the bare-metal M003 FS workloads), `objdump`/`nm`.
- gem5 version **25.1.0.1** (the source tree pinned in `gem5/`).

## 6. Build gem5

```bash
cd gem5
PYTHON_CONFIG=/opt/python3.11/bin/python3.11-config \
    scons build/ARM/gem5.opt -j $(nproc)
```

Binary: `gem5/build/ARM/gem5.opt` (ISA=ARM, RUBY/CHI protocol — required for the
VExpress_GEM5_V1 full-system M003 config).

## 7. Build workloads

```bash
python3 scripts/gen_workloads.py     # SE: m001/m002/m004/m005 (.S + ELF + symbols.tsv)
python3 scripts/gen_m003_fs.py       # FS: m003 EL1h (.S + ELF + symbols_m003_fs.tsv)
```

Outputs land in `workloads/rob/`. ELF binaries are rebuilt from `.S` sources
(`gcc -nostdlib -static`, M003 adds `-Wl,-Ttext-segment=0x80000000`).

## 8. Run experiments

### 8.1 Control baselines (25 total)

```bash
python3 scripts/driver.py --model m001 --phase control --outroot validation/runs --version final
# ... m002, m004, m005 (SE)
python3 scripts/driver_m003.py --phase control   # m003 (FS)
```

### 8.2 Fault samples (75 total)

```bash
python3 scripts/driver.py --model m001 --outroot validation/runs --version final
# ... m002, m004, m005 (SE)
python3 scripts/driver_m003.py --phase all        # m003 (FS), control + 3 faults/context
```

### 8.3 Convenience entry points

```bash
./scripts/build_gem5.sh        # clean-ish rebuild
./scripts/build_workloads.sh   # regenerate all 4 SE + 1 FS workload sets
./scripts/run_controls.sh      # 25 controls
./scripts/run_all_faults.sh    # 75 faults (+ M003 controls)
./scripts/validate_results.sh  # classify SDC/Masked + completeness
```

### 8.4 Reproduce one sample

```bash
# e.g. m005 C03 T03 (SDC) — prescan-agnostic single fault run
python3 scripts/driver.py --model m005 --context C03 \
    --outroot validation/single --version final
# a specific timing only:
python3 scripts/driver.py --model m005 --context C03 --phase fault \
    --outroot validation/single --version final   # runs T01/T02/T03
```

## 9. Result validation

`scripts/validate_results.sh` (or `python3 scripts/validate.py`) parses each
simulation's `RESULT=`/`ROB_EXIT_CODE=` (SE) or the M003 UART Oracle block, compares
Fault vs paired Control, and reports per-model/context/timing terminal classes.

Expected reference statistics:

| Model | Fault | SDC | ACTIVATED_MASKED |
|---|---:|---:|---:|
| M001 | 15 | 0 | 15 |
| M002 | 15 | 4 | 11 |
| M003 | 15 | 15 | 0 |
| M004 | 15 | 4 | 11 |
| M005 | 15 | 4 | 11 |
| **Total** | **75** | **27** | **48** |

## 10. Propagation-evidence outputs

Each sample directory (`{control,fault_T0x}`) contains:

- `rob_fault_events.csv` — structured fault-event trace (EventID → ParentEventID),
  recording injection, PCState (M004), producer WB / consumer rename (M005),
  phys-reg alloc/publish (M002), head-stall snapshots (M001), squash cutoffs
  (M005), fault/eligible/terminal events.
- `commit_trace.csv.gz` — CHAOSCommitTrace v2 commit stream (per-commit phys-reg
  tags/values + squash lines) — the propagation backbone.
- `sim_stdout.log` / `sim_stderr.log` — Guest Oracle + `CHAOS_CLIP_*` + exit cause.
- `config.ini` / `config.json` / `stats.txt`.

## 11. Evidence boundaries

- Physical-register **allocation / committed-map publish / old-reg release /
  consumer read** are DIRECTLY OBSERVED (M002 hooks). FreeList internal
  `addReg` calls are NOT individually recorded — reuse is *inferred* from the
  allocation/release sequence. Phys-reg index + allocation time prove
  allocation lifetime, **not** an explicit generation field.
- M003's C02 cookie (BRK imm16) is read+recorded by the handler but does not
  drive its control flow (by design).
- M003/M004 C03 "overwrite" and C04 "multi-consumer" semantics operate on the
  `marker` variable, while the Oracle is driven by `count`/`signature`/`RESULT`.

## 12. Git & dependency versions

- Reproducible from the pinned gem5 25.1.0.1 source tree in `gem5/`.
- Build requires Python 3.11 + scons (see §5).
- The authoritative commit (`ROB` branch) contains the full source closure;
  no dependence on host build caches or un-committed working copies.