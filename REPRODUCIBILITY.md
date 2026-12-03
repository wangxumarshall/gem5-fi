# Reproducibility Instructions

All commands run from `/home/sdc/gem5-fi-Cache/cache_fi` unless noted.
`GEM5=/home/sdc/gem5-fi-Cache/gem5/build/ARM/gem5.opt`.

## 0. Prepare gem5

```bash
cd /home/sdc/gem5-fi-Cache
git -C gem5 checkout 52c29ca7794821e0c1a8e72930e1c39e75e47182
patches/apply_patches.sh "${PWD}/gem5"
cd gem5 && scons build/ARM/gem5.opt -j"$(nproc)"
sha256sum build/ARM/gem5.opt   # reference c532defe... for the frozen build
```

`patches/apply_patches.sh` checks the commit, applies
`patches/gem5_tracked_changes.patch` (11 files) and copies
`patches/cache_fi.{cc,hh}` into `gem5/src/mem/cache/`.

## 1. Build workloads

```bash
cd /home/sdc/gem5-fi-Cache/cache_fi
python3 scripts/gen_workloads.py        # M001-M004/M006 SE + M005 FS ELFs
python3 scripts/gen_m005_r4.py          # M005 FS manifest PC range/identity
python3 scripts/gen_m004_sw_r5.py       # CACHE-M004-C03-SW supplement
python3 scripts/gen_m005_se_r5.py       # dual-core O3 SE M005 (C01-C05)
python3 scripts/gen_m005_payload.py     # fs/payloads/*.rcS
```

Requirements: `aarch64-openEuler-linux-gcc`, `llvm-nm`, `llvm-objdump`,
`llvm-strip`.

## 2. Single-core SE models (M001, M002, M003, M004, M006)

Fault-off controls and the 5x3 fault candidates:

```bash
python3 scripts/campaign.py control --jobs 8 --tag REPRO
python3 scripts/campaign.py fault   --jobs 8 --tag REPRO
```

Outputs: `results_REPRO/controls/<MODEL>-<CTX>/`,
`results_REPRO/faults/<MODEL>-<CTX>-<Txx>/` with `trace.jsonl`, `stdout.txt`,
`stderr.txt`, `meta.json`, `m5out/`.

One model/context only:

```bash
python3 scripts/campaign.py control --models CACHE-M003 --contexts C03 --tag REPRO
python3 scripts/campaign.py fault   --models CACHE-M003 --contexts C03 --tag REPRO
```

One sample manually (Control; Fault selects the K-th eligible event):

```bash
python3 scripts/run_one.py --model CACHE-M001 --context C01 --mode control \
  --out results_REPRO/manual --tag REPRO
python3 scripts/run_one.py --model CACHE-M001 --context C01 --mode fault \
  --timing T01 --ordinal 1 --n 8 --out results_REPRO/manual --tag REPRO
```

Timing rule: `T01=ceil(0.1N)`, `T02=ceil(0.5N)`, `T03=ceil(0.9N)`; the
fault-off control trace gives N. The frozen N/ordinal values are in
`CACHE_Final_Experiment_Manifest.md`.

M004 C03-SW supplement:

```bash
python3 scripts/run_one.py --model CACHE-M004 --context C03-SW --mode control \
  --out results_REPRO/m004_sw/control --tag REPRO
python3 scripts/run_one.py --model CACHE-M004 --context C03-SW --mode fault \
  --timing T01 --ordinal 2 --n 17 --out results_REPRO/m004_sw/T01 --tag REPRO
# T02 ordinal 9, T03 ordinal 16
```

## 3. M005 dual-core O3 SE candidate platform

```bash
python3 scripts/campaign_m005_se_r5.py control --jobs 5 --out-root results_REPRO_m005_se
python3 scripts/campaign_m005_se_r5.py fault   --jobs 5 --out-root results_REPRO_m005_se
```

One sample: `scripts/run_m005_se_r5.py --context C01 --mode control --out DIR`.
Configuration: `configs/se2_nsf.py` (two O3 cores, private L1/L2, filter-less
Classic crossbar). N=8, ordinals 1/4/8.

## 4. M005 frozen FS path (not completed)

```bash
GEM5 -d results_REPRO_fs configs/fs_m005.py --cpu Atomic --nsf --cores 2 \
  --readfile fs/boot_ckpt.rcS
python3 scripts/run_m005.py --context C01 --mode control --nsf \
  --checkpoint <checkpoint-dir> --out results_REPRO_fs/restore --timeout 21600
```

FS assets are external (see README/Manifest). The frozen FS campaign has zero
verified samples; this path is retained for completeness, not as a passed
experiment.

## 5. Evidence reconstruction (historical)

The final evidence builders operate on the frozen run directories:

```bash
python3 scripts/build_evidence_R3.py   # M001/M002/M006 (results_R3)
python3 scripts/build_evidence_R4.py   # M003/M004 R4
python3 scripts/build_evidence_R5.py   # M003/M004/M005 R5
python3 scripts/build_m003_r5.py
python3 scripts/build_m004_sw_r5.py
python3 scripts/build_m005_se_r5.py
python3 scripts/build_m004_r7.py       # M004 C03-SW memory identity
python3 scripts/build_m006_r7.py       # M006 C04 PRF chain
python3 scripts/make_xlsx_r3.py ; python3 scripts/make_xlsx_r4.py
python3 scripts/make_xlsx_r5.py
```

The R3/R4/R5/R7 result directories are kept on the server (not in Git);
paths and hashes are in `CACHE_Final_Cleanup_Audit.md`.

## 6. Checking a run

- `trace.jsonl`: `run_end` carries `eligible_total`, `applied_total`,
  `consumed_total`, `simulator_status`.
- `stdout.txt`: final 16-hex oracle (M005 SE: `M005SE_SUM=`).
- `meta.json`: ELF/config/gem5 SHA256, return code, command.
- Hook events: `m001_inject`, `m002_inject`, `m003_inject`, `m004_inject`,
  `m005_inject_skip`, `m006_inject`, followed by the model-specific
  propagation events.
