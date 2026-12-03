# CACHE Reproducibility Validation

Validation date: 2026-12-03. No official experiment result was overwritten;
smoke outputs were written to `results/validation_final/` (untracked).

## Static checks

| Check | Result |
|---|---|
| Hook functions present in `patches/cache_fi.cc` | M001/M002/M003/M004/M005/M006 all present |
| Hook call sites in `patches/gem5_tracked_changes.patch` | all six present (base.cc, cache.cc, base_set_assoc.hh) |
| SE/FS workload ELFs | 31 entries in `workloads/build/manifest.json` (30 + C03-SW) |
| M005 SE workloads | 5 source/ELF entries in `workloads/m005_se/manifest.json` |
| Contexts | C01–C05 for all six models |
| Timings | T01/T02/T03 logic in `campaign.py`, `campaign_m005_se_r5.py`, `run_one.py` |
| Configs | `configs/se.py`, `configs/se2_nsf.py`, `configs/fs_m005.py` |
| Python syntax | all tracked `scripts/*.py` compile (`py_compile`) |
| gem5 binary | `gem5/build/ARM/gem5.opt` SHA256 `c532defe…` present |
| Patches | `patches/apply_patches.sh` checks commit and applies 11-file diff + 2 new files |

## Smoke tests actually executed

One fault-off Control per model (SE), using the final code and paths:

| Model/Context | N | applied | simulator_status | oracle |
|---|---:|---:|---|---|
| CACHE-M001 C01 | 8 | 0 | normal_exit | `0000000000009349` |
| CACHE-M002 C01 | 65 | 0 | normal_exit | `aaaaaaaaaaaaaa80` |
| CACHE-M003 C01 | 4 | 0 | normal_exit | `0000000000000000` |
| CACHE-M004 C03-SW | 17 | 0 | normal_exit | `0000000000011088` |
| CACHE-M006 C01 | 4 | 0 | normal_exit | `0000000000000000` |
| CACHE-M005 SE C01 | 8 | 0 | normal_exit | `M005SE_SUM=000000000000801c` |

All six hooks and their workload/config/runner chains execute. The counts
match the frozen fault-off N values (M001 C01=8, M002 C01=65, M003 C01=4,
M004 C03-SW=17, M006 C01=4, M005 SE=8).

## Per-model entry points

| Model | Build | Run | Hook |
|---|---|---|---|
| M001 | gen_workloads.py | campaign.py / run_one.py | cacheFiM001Satisfy |
| M002 | gen_workloads.py | campaign.py / run_one.py | cacheFiM002Access |
| M003 | gen_workloads.py | campaign.py / run_one.py | cacheFiOnFill |
| M004 | gen_workloads.py + gen_m004_sw_r5.py | campaign.py / run_one.py | cacheFiOnWriteback |
| M005 SE | gen_m005_se_r5.py | campaign_m005_se_r5.py / run_m005_se_r5.py | cacheFiM005SkipSnoop |
| M005 FS | gen_workloads.py + gen_m005_payload.py | configs/fs_m005.py + run_m005.py | cacheFiM005SkipSnoop |
| M006 | gen_workloads.py | campaign.py / run_one.py | cacheFiM006Victim |

## Not validated by execution

- M005 frozen FS campaign: the FS assets/checkpoint exist and the config path
  is intact, but the platform remains BLOCKED (0 verified samples). No FS run
  was performed in this cleanup round because it cannot produce an Oracle
  within budget; this is an experiment limitation, not a code gap.
- Full 90-sample campaign was not rerun by design; historical frozen results
  remain the authoritative experiment outputs.
- M004 frozen C03 remains BLOCKED_NO_LEGAL_CANCEL; C03-SW remains a
  supplement and is not counted into the frozen 12/15.
- M006 remains Performance-only.

## Conclusion

The repository contains complete source, hooks, configs, workloads, runners
and evidence builders for M001–M006; all SE entry points pass a Control smoke
test. The only non-executed path is the frozen M005 FS platform, blocked for
experimental reasons.

## Path portability note

`cache_fi/workloads/build/manifest.json` and
`cache_fi/workloads/m005_se/manifest.json` store absolute server paths
(`/home/sdc/gem5-fi-Cache/cache_fi/...`) for ELF and source files, because the
runners consume them directly. Reproduction on this server is unaffected. If
the repository is relocated, regenerate the workloads/manifests
(`gen_workloads.py`, `gen_m004_sw_r5.py`, `gen_m005_se_r5.py`) or rewrite the
manifest paths before running. `configs/fs_m005.py` also uses the recorded
absolute FS asset path.
