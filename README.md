# gem5-fi-Cache — Cache/Coherence Fault-Injection Repository

This is the frozen, reproducible code repository for the Cache/Coherence
fault-injection experiments on the gem5 ARM full-system/SE platforms.

## Research scope

Six fault models, five execution contexts (C01–C05) and three dynamic
timings (T01/T02/T03) each:

| Model | Domain | Fault |
|---|---|---|
| CACHE-M001 | L1I | resident instruction bit flip |
| CACHE-M002 | L1D | wrong-way data substitution |
| CACHE-M003 | L2 | fill-install data bit flip |
| CACHE-M004 | L2 | dirty writeback payload bit flip |
| CACHE-M005 | L1D coherence | snoop invalidation suppression |
| CACHE-M006 | L2 | wrong victim selection (performance-only) |

The authoritative experiment plan is
`inputs/gem5-fi-Cache_Coherence-Final-Paper-Experiment-Plan.xlsx`
(SHA256 `e5e9f161ec8c62e18c5a512e9f917ff119b13fc303335b5241a9f40611f5546d`).

## Layout

```
inputs/                     authoritative Excel plan
patches/                    gem5 patch set, new cache_fi.{cc,hh}, apply script
cache_fi/configs/           se.py, se2_nsf.py, fs_m005.py
cache_fi/workloads/src/     AArch64/C workload sources (M001–M006)
cache_fi/workloads/build/   SE/FS ELFs + manifest.json (30 workloads + C03-SW)
cache_fi/workloads/m005_se/ dual-core O3 SE M005 sources/ELFs/manifest
cache_fi/workloads/*.ld     linker scripts
cache_fi/fs/                FS boot/checkpoint rcS and M005 payloads
cache_fi/scripts/           generators, runners, campaigns, evidence builders
README.md                   this file
REPRODUCIBILITY.md          executable reproduction instructions
CACHE_Final_Experiment_Manifest.md
CACHE_Final_Cleanup_Audit.md
CACHE_Reproducibility_Validation.md
```

## Environment

- gem5 commit `52c29ca7794821e0c1a8e72930e1c39e75e47182`, branch `CACHE`,
  remote `git@github.com:wangxumarshall/gem5-fi.git` (external checkout at
  `/home/sdc/gem5-fi-Cache/gem5`).
- Apply `patches/apply_patches.sh <gem5-checkout>`; build with
  `scons build/ARM/gem5.opt -j$(nproc)` (build_opts/ARM: ARM ISA, RUBY/CHI).
- Cross compiler `aarch64-openEuler-linux-gcc`; `llvm-nm`, `llvm-objdump`,
  `llvm-strip`; Python 3.11, scons.
- M005 FS assets (external, not in repo):
  `/home/sdc/gem5-fi-ding/gem5-fs/{vmlinux,ubuntu.img,boot.arm64}`
  (SHA256 in `CACHE_Final_Experiment_Manifest.md`).

## Run entry points

- Workload build: `python3 scripts/gen_workloads.py`,
  `scripts/gen_m004_sw_r5.py`, `scripts/gen_m005_se_r5.py`,
  `scripts/gen_m005_payload.py`.
- SE controls/faults: `scripts/campaign.py control|fault --tag <TAG>` or a
  single sample via `scripts/run_one.py`.
- M005 dual-core SE: `scripts/campaign_m005_se_r5.py control|fault`.
- M005 FS: `configs/fs_m005.py` and `scripts/run_m005.py`.

Results are written under `results_<TAG>/` (SE), `results_repro_m005_se/`
(M005 SE) or the `--out` directory; historical R1–R7 evidence remains under
`results*/` and `cache_fi/results*/` but is not tracked by Git.

See `REPRODUCIBILITY.md` for exact commands.
