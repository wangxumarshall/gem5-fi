# gem5-fi-IFU — IFU / Fetch-Stage Fault-Injection Repository

This is the frozen, reproducible code repository for the **IFU (Instruction Fetch
Unit)** fault-injection experiments on gem5's ARM O3CPU. It contains the minimum
source set required to rebuild gem5 with the IFU fault-injection hooks and to
re-run the final formal experiment matrix from scratch.

- Four fault models (M001–M004)
- Five execution contexts (C01–C05)
- Three dynamic injection timings (T01 / T02 / T03)
- **60 formal Fault** samples, **20 Control**, **20 Golden prescans**, **20 Golden0**
  raw-event counts, **4 Pilot**

## 1. Fault models

| Model | Mechanism | Injection site |
|---|---|---|
| M001 | PC generation logic: local sequential next-PC changed P+4 → P+8, skipping a victim instruction | `Fetch` local `next_pc` selection (after BAC `updatePC`) |
| M002 | Fetch Buffer historical instruction-word retention: target slot restored from the previous accepted segment | Fetch Buffer single-slot retention |
| M003 | Decoder instruction-word source-slot selection: 4 B word sourced from a donor slot | decoder 4 B source mux (pre-Decode) |
| M004 | FetchQueue head delivery delay: target held at the head for exactly 2 O3 cycles | FetchQueue head publish/pop gate |

Each model is defined by `IFU_MODEL` plus the per-case PC/offset fields in
`when_5x3/manifest.json`. The four models must not be changed; the semantics are
frozen together with the results below.

## 2. Contexts and timings

- **C01–C05**: execution-context variants (operand/consumer layout, dependency
  chain, branch/speculation proximity). Per-model definitions are in `manifest.json`.
- **T01/T02/T03**: per (model, context) the fault-free prescan (**Golden**) counts
  the eligible dynamic events `N`; the injected ordinal is
  `T01=ceil(0.1·N)`, `T02=ceil(0.5·N)`, `T03=ceil(0.9·N)`.

## 3. Frozen results (must be reproduced, not changed)

| Model | SDC | Masked | Squashed | Delay |
|---|---:|---:|---:|---:|
| M001 | 12 | 3 | 0 | 0 |
| M002 | 12 | 3 | 0 | 0 |
| M003 | 8 | 2 | 5 | 0 |
| M004 | 0 | 0 | 0 | 15 |
| **Total** | **32** | **8** | **5** | **15** |

60/60 Fault `injection_applied=1`; 20/20 Control `CONTROL_PASS` (mutation count 0);
20/20 functional-config pairing PASS.

## 4. Repository layout

```
.
├── README.md
├── .gitignore                  # gem5/ and all regenerated outputs are ignored
├── inputs/
│   └── gem5-fi-IFU-Final-Paper-Experiment-Plan.xlsx   # authoritative plan (SHA256 below)
├── patches/
│   ├── IFU_gem5.patch          # base 52c29ca → IFU implementation (incl. decode_squash hook)
│   ├── gem5_tracked_changes.patch
│   ├── ifu_fault.cc / ifu_fault.hh
│   ├── apply_patches.sh
│   ├── gem5_base_commit.txt    # 52c29ca7794821e0c1a8e72930e1c39e75e47182
│   ├── gem5_impl_commit.txt    # 16a945d9cd099299360692acda9a3322c3d01fae
│   ├── gem5_branch.txt / gem5_opt_sha256.txt / gem5_remotes.txt
├── when_5x3/                   # experiment harness (script ROOT)
│   ├── manifest.json           # 20 cases: model/context/PC/offsets/expected pairs/elf_sha256
│   ├── src/                    # 20 AArch64 workload sources + ifu_common.c + ifu.ld
│   ├── build/                  # 20 prebuilt ELF (match manifest.json elf_sha256)
│   └── scripts/                # see §8
└── docs/                       # cleanup audit, reproduction guide, GitHub release report
```

The external **gem5** working tree is **not** vendored; it must be placed at
`../gem5` relative to this repository root (i.e. a sibling of `when_5x3/`) and
built from the base commit + patch (see §5).

## 5. Build gem5 (external dependency)

```bash
git clone <gem5-source> ../gem5            # any mirror of the base history
cd ../gem5
git checkout 52c29ca7794821e0c1a8e72930e1c39e75e47182
../gem5-fi-IFU/patches/apply_patches.sh . # or: git apply <repo>/patches/IFU_gem5.patch
scons build/ARM/gem5.opt -j "$(nproc)"
sha256sum build/ARM/gem5.opt               # recorded: see patches/gem5_opt_sha256.txt
```

- gem5 base commit: `52c29ca7794821e0c1a8e72930e1c39e75e47182`
- IFU implementation commit (frozen): `16a945d9cd099299360692acda9a3322c3d01fae`
- The patch adds `src/cpu/o3/ifu_fault.{cc,hh}`, wires the hooks into
  `SConscript`, `fetch.cc`, `decode.cc`, `cpu.cc`, `cpu.hh`, and adds the
  minimal `decode_squash` trace hook used to prove M003-T01 front-end clears.
- Build environment used for the frozen run: aarch64 openEuler 24.03, GCC 12.3.1,
  Python 3.11.6, gem5 25.1.0.1, SCons 4.5.2. The exact `gem5.opt` SHA256 depends
  on the toolchain; functional behaviour is deterministic.

## 6. Build workloads (optional — prebuilt ELF are included)

```bash
cd when_5x3
python3 scripts/gen_workloads.py       # requires aarch64-linux-gnu-gcc + llvm-nm/objdump
```

`gen_workloads.py` regenerates `src/*.S`, `build/*.elf`, and `manifest.json` and
verifies target/victim/donor/consumer PCs and 64 B segment alignment. The
committed ELF let you skip this step; their SHA256 are pinned in `manifest.json`
(`elf_sha256`) and must not change.

## 7. Run the full experiment

```bash
cd when_5x3
python3 scripts/run_campaign.py        # 124 runs: golden0+golden+control+fault(3 timings)+pilot per case
python3 scripts/analyze.py             # build chains.json + propagation/*.json
python3 scripts/config_pairing.py      # build control_pairing.* (functional-config pairing)
python3 scripts/reclassify.py          # copy chain Terminal into campaign_status
python3 scripts/gen_reports.py         # regenerate Markdown reports → ../deliverables/docs
python3 scripts/gen_excel.py           # regenerate EXECUTED xlsx   → ../deliverables/
```

- `run_campaign.py` performs the **Golden prescan**, **Golden0** raw-event count,
  **Control**, **Pilot**, and the **60 formal Fault** runs (3 timings × 20 cases),
  writing `runs/`, `campaign_status.*`, `timing_plan.json`, `golden/`.
- It never touches the original inputs; it reads `manifest.json` and the ELF.
- To reproduce the frozen result table, the fixed inputs in this repository
  (ELF + manifest + gem5 patch) must be used unchanged.

A single sample can be re-run manually with the environment variables used by
`run_campaign.py` (`IFU_MODEL`, `IFU_CONTEXT`, `IFU_TIMING_ID`, `IFU_SELECT_ORDINAL`,
…); see `scripts/run_campaign.py::run_one` for the complete env contract.

## 8. Scripts

| Script | Role |
|---|---|
| `gen_workloads.py` | generate workload sources / ELF / manifest |
| `run_campaign.py` | golden0/golden/control/pilot/fault campaign driver |
| `add_golden0.py` | backfill Golden0 rows if needed |
| `analyze.py` | parse IFU+IEX traces → `chains.json` + `propagation/` |
| `config_pairing.py` | functional-config SHA pairing (Control vs Fault) |
| `reclassify.py` | fold chain Terminal into `campaign_status` |
| `gen_reports.py` | Markdown reports (per-model + summary + statistics) |
| `gen_excel.py` | fill the `_EXECUTED.xlsx` workbook |
| `ifu_se.py` | gem5 Arm O3 SE configuration |

`ROOT` for all scripts is `when_5x3/`; `GEM5` resolves to `../gem5/build/ARM/gem5.opt`.

## 9. Oracle and statistics

- **Oracle**: the expected output pairs are pinned per case in
  `manifest.json` (`expected_control_pair`, `expected_fault_pair`). Terminal
  classification (SDC / ACTIVATED_MASKED / SQUASHED / DELIVERY_DELAY_ONLY) is
  computed in `run_campaign.py::classify` and refined from observed commit/squash
  state in `analyze.py` (M003-T01 uses the direct `decode_squash` IFU event).
- **Statistics**: `gen_reports.py` aggregates the terminal counts per model from
  `chains.json`; the frozen totals are the table in §3.

## 10. External dependencies

- A gem5 source tree with the base commit history (not vendored here).
- aarch64 cross-toolchain (`aarch64-linux-gnu-gcc`) only if rebuilding workloads.
- Python 3 with `openpyxl` (for `gen_excel.py`).

## 11. Provenance

- Authoritative experiment plan: `inputs/gem5-fi-IFU-Final-Paper-Experiment-Plan.xlsx`
  (SHA256 `ed0f4bac53a72a7f44a1d75b0fcd20921c24aab1ebc972d304f6740e1de31486`).
- gem5 base `52c29ca…`, IFU implementation `16a945d…`, branch `IFU`.
- Raw traces, the final evidence package and the v3.2 research archive are kept
  **outside** this code repository (see `docs/IFU_Repository_Cleanup_Audit.md`).
