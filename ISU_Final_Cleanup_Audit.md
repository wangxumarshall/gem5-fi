# ISU Final Cleanup Audit

**Date:** 2026-12-15
**Server:** 0202 (aarch64, openEuler)
**Original project:** `/home/sdc/gem5-fi-ISU/`
**Staging repository:** `/home/sdc/ISU_Final_Delivery/Repo_Staging/gem5-fi-ISU/`

## Scope

The original project was **not deleted**. Cleanup was performed in an
independent staging tree. The staging branch is based on remote
`origin/main` commit `f104bd830ddb892c20b54047b5e820ebe9430a73` and replaces
the main-repository tree with the minimal ISU repository.

## Before / after

| Metric | Original | Staging repository |
|---|---:|---:|
| Files | 21,813 | 51 |
| Size | ~19 GB | 716 KB (excluding `.git`) |
| gem5 build products | 9.7 GB | excluded |
| Raw evidence/results | 8.2 GB | excluded from Git; preserved in evidence ZIP |
| Historical artifacts | 5.5 MB + base repo history | excluded |

The staging branch carries 11,290 staged tree deletions (the remote main tree)
and 51 ISU files (77 additions/modifications including the audit/README).

## Removed from the repository tree (not deleted from disk)

| Category | Path / examples | Reason |
|---|---|---|
| gem5 build products | `CHAOS/gem5/build/` | rebuildable; ~9.7 GB |
| base-repository artifacts | `artifacts/` | unrelated historical unit experiments |
| historical docs/campaigns | `docs/`, `campaigns/`, `fi_research/`, `tests/`, `tools/`, `schemas/` | base repo material, not ISU reproduction |
| historical logs | `build*.log`, `rebuild*.log`, `*_phase*.log`, `closure_supplement*.log` | intermediate logs; key build log archived |
| temporary caches | `__pycache__/`, `.pyc` | regenerable |
| smoke workdir | `runs/` | temporary smoke output |
| duplicate result zips | old lite/full zips under `results/` | superseded by delivery evidence package; originals preserved |

## Archived (not deleted)

The complete original tree and all experimental evidence remain on 0202.
Delivery archives:

- `/home/sdc/ISU_Final_Delivery/Audit/project_inventory_size_mtime.tsv`
- `/home/sdc/ISU_Final_Delivery/Audit/project_inventory_sha256.txt`
- `/home/sdc/ISU_Final_Delivery/ISU_5x3_Final_Fault_Injection_Evidence_Package.zip`
- `/home/sdc/ISU_Final_Delivery/Repo_Staging/gem5-fi-ISU/` (minimal code tree)

## Retained in the ISU repository

- `patches/ISU_gem5.patch` — base-commit patch containing all formal ISU hooks
- `inputs/` — original Excel and execution Excel
- `isu_5x3/configs/isu_5x3.py` — SE/CPU/FUPool/M004 configuration
- `isu_5x3/src/` — W01–W04 workload assembly
- `isu_5x3/build/` — 20 W01–W04 × C01–C05 ELFs
- `isu_5x3/scripts/` — runner, oracle, analysis, V2/V3 extractors
- `isu_5x3/manifests/` — 80-run ledger, run manifest, source version manifest
- `isu_5x3/reproduction/` — BUILD.md, REPRODUCE.md
- `README.md`, `.gitignore`

## Unknown / retained files

No file of uncertain purpose was deleted. The original tree remains intact for
re-audit.

## Blockers

The following required final documents are missing and were **not substituted**:

- four final propagation reports M001–M004
- `ISU_Unit_Summary_Final.md`
- `ISU Design-v0.2_Final.xlsx`

These block Git publication under the task's "all checks passed" rule.
