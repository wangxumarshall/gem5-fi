# gem5-fi Dispatch: reproducible fault-injection repository

Dispatch-unit fault injection on gem5 25.1.0.1, AArch64 little-endian, O3CPU, SE mode,
single core/thread. This branch contains the full patched gem5 source plus the final
Dispatch experiment assets.

## Fault models

| Model | Name | Injection |
|---|---|---|
| DISP-M001 | IQ_ADMISSION_ALTERNATE | after findIQ selects IQ0, the target DynInst's owner IQ is redirected to a real, capable, free IQ1 |
| DISP-M002 | LQ_FALSE_FULL_ONE_DECISION | one false lqFull for the target load at IEW dispatch; normal block/skid/retry |
| DISP-M003 | IQ_FALSE_FULL_ONE_DECISION | one false IQ admission result for the target IntAlu instruction; normal block/skid/retry |

Eligibility is evaluated at the hook for every dynamic target event; a later squash is
recorded but never used to filter timing. Timings T01/T02/T03 = ceil(0.1/0.5/0.9 * N).

## Experiment matrix

3 models x 5 contexts (C01 baseline, C02 activation variation, C03 limited dependency,
C04 extended dependency, C05 control/speculation) x 3 timings = 45 fault conditions,
plus 15 matched controls and 15 golden prescans. See `experiment_matrix.csv` and
`controls.csv`. C05 has 3 separate SUPPLEMENTARY squash-targeted runs.

## Source changes

- `src/cpu/o3/disp_fi.hh`, `src/cpu/o3/disp_fi.cc`: injector + propagation tracer.
- `src/cpu/o3/inst_queue.cc`: M001 owner redirect, M003 admission query, IQ issue/squash hooks.
- `src/cpu/o3/iew.cc`: M002 lqFull predicate, dispatch admission/block/skid/retry, execute/writeback, branch squash.
- `src/cpu/o3/rename.cc`: architectural/physical register and per-version producer tracking.
- `src/cpu/o3/commit.cc`: commit and retire-squashed hooks.
- `src/cpu/o3/lsq.cc`: LQ insert hook.
- Full diff: `dispatch/patches/source_changes_v2.diff`.

## Layout

```
dispatch/
  README.md, REPRODUCE.md, EVIDENCE_INDEX.md
  experiment_matrix.csv, controls.csv
  configs/disp_se.py
  workloads/{src,build,disasm,oracle}, gen_dispatch_workloads.py, build.sh
  scripts/{run_one.sh,run_campaign.py,analyze_v2.py,run_supp_c05.py,make_index_v2.py}
  patches/source_changes_v2.diff
  source/disp_fi.{hh,cc}
  inputs/gem5-fi-Dispatch-Final-Paper-Experiment-Plan.xlsx
  evidence/{EVIDENCE_INDEX.md,v2_EVIDENCE_ZIP.sha256,v2_SHA256SUMS.txt}
  docs/P0_R2_AUDIT.md
```

## Build and run

See `REPRODUCE.md`. Quick start:

```
scons build/ARM/gem5.opt -j16
bash dispatch/workloads/build.sh
python3 dispatch/scripts/run_campaign.py prescan
python3 dispatch/scripts/run_campaign.py all
python3 dispatch/scripts/analyze_v2.py
```

The official frozen results are in `Dispatch_Final_Propagation_Evidence_0101_v2.zip`
(SHA256 in `evidence/`); this repository does not re-run or alter them.

## Provenance

- gem5 base: 25.1.0.1; base commit 4f7bb2a (RNU); Dispatch commits 2c0627a and 2224c96.
- Official verified binary SHA256: e426cf4c878238393cdb3f2236e0c602c06d1d16fd6001feb34962e9726a41bf.
- Original plan SHA256: 3bcecdec49a6223abd4457311237cf6e9057957dd748630bf9c8ca07c0c330e2.
