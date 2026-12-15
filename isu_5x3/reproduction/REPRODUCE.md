# Reproduce the ISU 5×3 formal experiment

## Environment

- AArch64 little-endian host
- gem5 O3 CPU, SE mode, one core / one thread
- gem5 25.1.0.1 built from the base tree + `patches/ISU_gem5.patch`
- Python 3.11 for gem5; Python 3 for analysis scripts

## Formal experiment shape

- Models: M001, M002, M003, M004
- Contexts: C01–C05
- Timings: T01/T02/T03 = ceil(10%/50%/90% × N) eligible-event ordinals
- 60 Fault runs
- 20 independent Matched Control runs; each control trace supplies three timing target slices

## Commands

From the repository root:

```bash
# 1. Build gem5 from the base tree + patch (see BUILD.md)
# 2. Build workloads
make -C isu_5x3 -j20

# 3. Run 20 controls and 60 faults
python3 isu_5x3/scripts/run_isu_5x3.py all

# 4. Generate reduced evidence tables
python3 isu_5x3/scripts/analyze_isu_5x3.py
python3 isu_5x3/scripts/make_status_report.py
```

The runner writes to `results/ISU_5x3_Final/` by default and does not modify
the original plan Excel.

## Targeted V2/V3 material

The C05 branch trace and M003 LSU trace were produced by targeted reruns:

```bash
python3 isu_5x3/scripts/rerun_closure_v2.py
python3 isu_5x3/scripts/make_closure_supplement_v2.py
python3 isu_5x3/scripts/make_correction_patch_v3.py
```

V3 is an offline correction of metadata and evidence extraction; it is not a
new fault-injection campaign.

## Smoke tests

Representative Smoke Tests (C01-T01 per model, Fault + Control, 8 runs total)
were executed from the clean verification tree. See
`/home/sdc/ISU_Final_Delivery/Audit/smoke_tests/`.
