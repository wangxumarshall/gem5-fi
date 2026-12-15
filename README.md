# gem5-fi ISU — ISU 5×3 fault-injection repository

This branch contains the minimal reproducible ISU unit repository for the
formal ISU 5×3 fault-injection experiment.

## Status: FINAL REPOSITORY

The reproducible code, workloads, configuration, scripts and manifests are
complete. Final propagation reports, the ISU unit summary and the
Design-v0.2 Final document are maintained separately by the project owner and
are intentionally not part of this repository.

## Formal experiment
## Formal experiment

| Item | Count |
|---|---:|
| Models | 4 |
| Contexts | 5 |
| Dynamic timings | 3 |
| Fault runs | 60 |
| Independent Controls | 20 |
| Total formal runs | 80 |

Models:

- **M001** `INT_IQ_LOCAL_READY_EARLY` — indexed local source-ready before
  `addToDependents`.
- **M002** `SIMD_LOCAL_WAKE_DEFER_4` — defer the target SIMD local
  `markSrcRegReady` + `addIfReady` by 4 CPU cycles.
- **M003** `LOAD_READY_CANDIDATE_SKIP_ONE` — skip one ready-cacheable-LDR
  candidate traversal without mutating the queue/budget/FU.
- **M004** `FU_INTALU_REQUEST_TO_INTMULT` — local IntAlu FU request becomes
  IntMult; the DynInst OpClass remains IntAlu; actual SharedIntAluMult grant
  is required for activation.

Timings are `ceil(10%/50%/90% × N)` eligible-event ordinals per
Model×Context, not fixed ticks, instruction numbers or cycle modulo.

## Directory layout

```text
README.md
ISU_Final_Cleanup_Audit.md
SHA256SUMS.txt
inputs/                     original/execution Excel plans
patches/                    ISU_gem5.patch, base commit, apply script
isu_5x3/
  configs/                  SE / CPU / FUPool / IQ config
  src/                      W01–W04 workload assembly
  build/                    W01–W04 × C01–C05 ELFs
  scripts/                  runner, prescan/timing, oracle, analysis, V2/V3
  manifests/                80-run ledger, run manifest, source manifest
  reports/                  BLOCKED note for missing final reports
  reproduction/             BUILD.md, REPRODUCE.md
```

The complete raw evidence is in
`ISU_5x3_Final_Fault_Injection_Evidence_Package.zip` plus the V2/V3 correction
packages, not in this Git tree.

## Quick start

See `isu_5x3/reproduction/BUILD.md` and `REPRODUCE.md`.

## Git publication

Target repository: `https://github.com/wangxumarshall/gem5-fi.git`
Target branch: `ISU`.

The branch is based on remote `origin/main` and is pushed without force.
`main` is not modified and other unit branches are not touched.
