# CACHE Final Experiment Manifest

Authoritative plan: `inputs/gem5-fi-Cache_Coherence-Final-Paper-Experiment-Plan.xlsx`
SHA256 `e5e9f161ec8c62e18c5a512e9f917ff119b13fc303335b5241a9f40611f5546d`.
gem5 commit `52c29ca7794821e0c1a8e72930e1c39e75e47182`; frozen build SHA256
`c532defe9ee92b5bdcc6de9a69dbd794a0037d8f799c6989dbf47095cd9f5b7c`.

N and ordinals are the frozen fault-off counts (`T01/T02/T03 =
ceil(0.1N)/ceil(0.5N)/ceil(0.9N)`, all distinct).

| Model | Context | N | T01/T02/T03 | Runner | Config | Final status |
|---|---|---:|---|---|---|---|
| M001 | C01–C04 | 8 | 1/4/8 | campaign.py / run_one.py | configs/se.py | 15 VERIFIED (R3) |
| M001 | C05 | 32 | 4/16/29 | campaign.py | configs/se.py | VERIFIED |
| M002 | C01,C02,C04,C05 | 65 | 7/33/59 | campaign.py | configs/se.py | 15 VERIFIED (R3) |
| M002 | C03 | 130 | 13/65/117 | campaign.py | configs/se.py | VERIFIED |
| M003 | C01,C02,C04,C05 | 4 | 1/2/4 | campaign.py | configs/se.py | 15 VERIFIED (R3; C03 R5) |
| M003 | C03 | 8 | 1/4/8 | campaign.py (R5) | configs/se.py | T01/T02 PROVEN_MASKED; T03 epoch-2 SDC |
| M004 | C01,C02,C04,C05 | 17 | 2/9/16 | campaign.py | configs/se.py | VERIFIED (direct propagation) |
| M004 | C03 | 19 | 2/10/18 | campaign.py | configs/se.py | **BLOCKED_NO_LEGAL_CANCEL** (3) |
| M004 | C03-SW | 17 | 2/9/16 | run_one.py | configs/se.py | supplement: app-output masked, memory corrupted |
| M005 | SE C01–C05 | 8 | 1/4/8 | campaign_m005_se_r5.py | configs/se2_nsf.py | 5 Control + 15 Fault candidate VERIFIED |
| M005 | FS C01–C05 | N/A | N/A | run_m005.py | configs/fs_m005.py | **0 verified; BLOCKED_PENDING_O3_RESTORE** |
| M006 | C01–C05 | 4 | 1/2/4 | campaign.py | configs/se.py | 15 VERIFIED, Performance-only; C04 PRF closed (R7) |

## Model implementations

| Model | Hook location (patched gem5) | Primary trace events |
|---|---|---|
| M001 | `BaseCache::satisfyRequest` → `cacheFiM001Satisfy` | `m001_inject`, `m001_fetch_response` |
| M002 | `BaseSetAssoc::accessBlock` → `cacheFiM002Access` | `m002_inject`, `m002_data_returned` |
| M003 | `BaseCache::handleFill` → `cacheFiOnFill` | `m003_l2_fill_install`, `m003_inject` |
| M004 | `BaseCache::writebackBlk` → `cacheFiOnWriteback` | `m004_inject`, writebuffer/MemCtrl/memory events |
| M005 | `Cache::handleSnoop` → `cacheFiM005SkipSnoop` | `m005_snoop_hit_reader_l1d`, `m005_inject_skip` |
| M006 | `BaseSetAssoc::accessBlock` victim → `cacheFiM006Victim` | `m006_l2_victim_decision`, `m006_inject` |

CPU-side observation reuses `cpu_load_packet_received`, `load_result_writeback`,
`cpu_src_read`, `consumer_writeback`, `cpu_commit`, `commit`, `squash`.

## Workloads

- SE/FS 30 workloads: `cache_fi/workloads/build/CACHE-M00X-C0Y` from
  `workloads/src/CACHE-M00X-C0Y.S` (M001–M004, M006) and `.c` (M005 FS),
  manifest `workloads/build/manifest.json`.
- M004 supplement: `workloads/build/CACHE-M004-C03-SW`.
- M005 dual-core SE: `workloads/m005_se/build/CACHE-M005-SE-C0Y`,
  manifest `workloads/m005_se/manifest.json`.

## Special frozen limitations (must remain visible)

- M004 C03: the three formal samples did not achieve a legal pre-visible
  WriteBuffer cancel/override; they remain BLOCKED and retain their actual
  propagation. C03-SW is a separate supplement, not an upgrade of C03.
- M005: the completed campaign is dual-core O3 **SE**; the frozen FS platform
  has zero verified samples. SE results must not be described as FS results.
- M006: Performance-only; the fault must not be reinterpreted as a data-error
  model.

## External dependencies

| Dependency | Path | Identity |
|---|---|---|
| gem5 | `/home/sdc/gem5-fi-Cache/gem5` | commit `52c29ca…`, branch `CACHE`, remote `git@github.com:wangxumarshall/gem5-fi.git` |
| FS kernel | `/home/sdc/gem5-fi-ding/gem5-fs/vmlinux` | SHA256 `9b9b9ce70bc6fb831461b527ccf36f124f1af8f3dc717d7ef13e62060aecfa7e` |
| FS disk | `/home/sdc/gem5-fi-ding/gem5-fs/ubuntu.img` | SHA256 `eb6d8091b9ec38a92bcc1b1b7e9ecd4a4cbcfe32f80c2b5db21ecf7ad3c96b3c` |
| FS bootloader | `/home/sdc/gem5-fi-ding/gem5-fs/boot.arm64` | SHA256 `37ca07b55da2c0843d6670bb0693d21159236e0c6b74526f531abaeeaab51bfd` |
| Atomic FS checkpoint | `cache_fi/results_R4/fs_boot_atomic_nsf/cpt.306921771500` | tick 306921771500, 29 MB, config SHA256 `83d7f2b1…` |

Toolchain: `aarch64-openEuler-linux-gcc`, `llvm-nm/objdump/strip`, scons,
Python 3.11.
