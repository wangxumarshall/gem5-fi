# CACHE Final Cleanup Audit

## Before

Top-level `/home/sdc/gem5-fi-Cache` (~20+ GB) contained the final code plus
multiple generations of duplicates:

```
audit/ bin/ build/ cache_fi/ configs/ delivery/ gem5/ inputs/ m5out/
plan_extract/ r3_audit/ reports/ results/ rootfs/ runs/ scripts/ traces/
workloads/ *.zip *.xlsx *.md
```

Key duplicate/unused groups found by reference audit:

- `bin/` (4.6 GB): four old `gem5.opt.cachefi*` binaries; current binary is
  `gem5/build/ARM/gem5.opt`.
- `build/` (2.2 GB): an old ARM build tree.
- `workloads/` (2.5 GB): early `w01..w06` ELFs and FS images; final workloads
  are `cache_fi/workloads/build/CACHE-M00X-*` and FS assets are external.
- top-level `configs/`, `scripts/`: early R1 drivers (different hashes/lines
  from final `cache_fi/configs`, `cache_fi/scripts`); top-level scripts
  reference `bin/gem5.opt.cachefi` and `workloads/w05_ubuntu.img`.
- `runs/`, `delivery/`, `reports/`, `traces/`, `audit/`, `r3_audit/`,
  `plan_extract/`, `rootfs/`, `m5out/`, `test_write.cc`: intermediate runs,
  expanded delivery copies, audit/plan scratch, stale output.
- `cache_fi/delivery/` (604 MB): expanded copies of the R2/R3/R4 packages;
  the corresponding ZIPs exist (top-level and `cache_fi/*.zip`) and contain
  the raw results (verified entry counts 1621/3095/812).
- `cache_fi/source/`: duplicate snapshots/diffs of `cache_fi.cc/hh`; the
  authoritative patch set is generated in `patches/`.
- `cache_fi/audit/`, `cache_fi/build_log.txt`: redundant identity/log files.
- legacy scripts `build_evidence.py`, `build_evidence_R2.py`: superseded by
  R3/R4/R5 builders; no final script imports them.

## Deletions performed

Every deletion was checked and recorded in
`CACHE_Final_Cleanup_Deleted_Dirs.csv` (file count, bytes, SHA256 of the
sorted path:size listing). No `rm -rf` was used on unexamined paths.

Deleted (23 targets, ~7.7 GB):

- top-level: `build/` (3,974 files), `bin/` (5), `configs/` (2),
  `scripts/` (6), `workloads/` (39), `runs/` (1,147), `delivery/` (1,219),
  `reports/` (4), `r3_audit/` (93), `plan_extract/` (33), `rootfs/` (6),
  `test_write.cc` (1); empty `traces/`, `audit/`, `m5out/`.
- `cache_fi/`: `delivery/` (5,295), `source/` (19), `audit/` (3),
  `build_log.txt`, `scripts/__pycache__/` (9),
  `scripts/build_evidence.py`, `scripts/build_evidence_R2.py`.

Reasons: superseded build products/binaries, early duplicate drivers and
workloads, expanded package duplicates (ZIPs retained), redundant source
snapshots/logs, and scripts replaced by the final evidence builders.

## Kept

- Final code: `cache_fi/{configs,fs,workloads,scripts}` including all six
  model Hooks' callers, C01–C05 workloads, ELF/manifest builds, M004 C03-SW
  and M005 SE workloads.
- `inputs/` with the authoritative Excel (unchanged).
- `patches/`: tracked gem5 diff (11 files), `cache_fi.{cc,hh}`, apply script,
  commit/branch/remote/status/gem5.opt SHA256.
- Root documentation: README, REPRODUCIBILITY, Manifest, this audit,
  Reproducibility Validation, `CACHE_Final_Cleanup_Deleted_Dirs.csv`.
- Historical evidence kept on disk but excluded from Git and the final ZIP:
  `results/` (R7 supplement), `cache_fi/results`, `results_R2/3/4/5`,
  `cache_fi/evidence*`, historical packages and status workbooks. These are
  the only copies of older raw traces, so they were not deleted.
- External: `gem5/` (14 GB, own Git repo/history) and the FS assets under
  `/home/sdc/gem5-fi-ding/gem5-fs`.

## After

```
/home/sdc/gem5-fi-Cache/
  inputs/                 authoritative Excel
  patches/                gem5 patch set + apply script
  cache_fi/               final code (configs, fs, workloads, scripts)
  gem5/                   external dependency (own Git history)
  results/                R7 supplement evidence (untracked)
  cache_fi/results*/ evidence*/ *.zip   historical evidence (untracked)
  README.md REPRODUCIBILITY.md CACHE_Final_*.md CACHE_Reproducibility_Validation.md
  CACHE_Final_Cleanup_Deleted_Dirs.csv .gitignore
```

`gem5/` is the only nested repository; the top-level repo is the single
authoritative Cache code repository. No second final/backup/frozen code
directory was created.

## External dependency / independent reproduction

The top-level repo is self-contained for code, patches, workloads and scripts,
but reproduction requires the external gem5 checkout and, for the frozen FS
path only, the FS assets listed in the Manifest. M001–M004/M006 SE and M005 SE
require only gem5 (patched) and the cross toolchain.

## Limits

- Historical raw results are not in Git or the final ZIP; they remain at the
  recorded server paths, with historical packages available as archives.
- The frozen FS path is incomplete by experiment status, not by cleanup.

## Follow-up deletions (recorded separately)

Six additional superseded files were removed after the directory cleanup and
logged with SHA256 in `CACHE_Final_Cleanup_Deleted_Files.csv`:

- `cache_fi/configs/se_test.py` (early smoke config);
- `cache_fi/scripts/make_package_r3.sh`, `make_package_r4.sh`,
  `make_package_r5.sh` (round-specific packagers; their ZIPs already exist);
- `cache_fi/scripts/make_audit_report.py`, `make_corrective_matrix.py`
  (R2/R3 report helpers superseded by the final builders).

`gen_m005_r4.py` is retained because the final M005 FS manifest PC fields are
produced by it; it is now listed in `REPRODUCIBILITY.md`.
