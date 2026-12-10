# BPU 制品清单 (v5.2.2)

## 目录结构

```
BPU_Final_Execution_Evidence_Package_v5_2_2_compact/
├── 01_reports/   9 份报告（6 份 v5.2.2 更新 + 3 份沿用 v5.2.1 内容）
├── 02_matrix/    75_fault / 25_control / 25_count / M004_RAS_All12_Identity_Audit_v5_2_1.csv
│                 / M004_RAS_Divergence_{AllEvents,Summary_All12,EmptyPop_Divergence_Correlation}_v5_2_2.csv
│                 / fetch_consumption_validation_all72.csv / matrix.json
├── 03_raw_data/  faults(72) / controls(24) / count_only(24) / blocked(M004-C03 ×3)
├── 04_source/
│   ├── upstream/ras.cc
│   ├── modified/  patches/  workloads/  elf/  disasm/
│   ├── scripts/   rebuild_m004_ras_audit.py / validate_ras_identity.py /
│   │              validate_ras_divergence.py / validate_fetch_consumption.py /
│   │              bpu_trace_validation.py / ...
│   └── build_manifest.json
├── 05_validation/
│   ├── M004_RAS_All12_Identity_Audit_v5_2_1.json
│   ├── M004_RAS_Divergence_{AllEvents,Summary_All12,EmptyPop_Divergence_Correlation}_v5_2_2.json
│   ├── fetch_consumption_validation_all72.json
│   ├── correction_pop_validation.json / source_provenance_validation.json
│   ├── oracle_validation.json / hash_validation.json / final_acceptance_checklist.json
│   └── historical/  (v5_1/ v5_2/ v5_2_1/ + SUPERSEDED_INDEX.md)
├── BPU_Historical_Provenance_v5_2_2.md
└── SHA256SUMS.txt
```

## 报告来源版本

| 文件 | 版本 | 说明 |
|---|---|---|
| BPU_Final_Execution_Summary_v5_2_2.md | v5.2.2 | 本轮更新 |
| BPU_Final_Acceptance_Report_v5_2_2.md | v5.2.2 | 本轮更新 |
| BPU_Reproduction_Guide_v5_2_2.md | v5.2.2 | 本轮更新 |
| BPU_Artifact_Inventory_v5_2_2.md | v5.2.2 | 本轮更新 |
| BPU_RAS_Native_Sidecar_Divergence_Analysis_v5_2_2.md | v5.2.2 | 本轮更新 |
| M004_RAS_Audit_Reproduction_Test_v5_2_2.md | v5.2.2 | 本轮更新 |
| BPU_RAS_Correction_Pop_Audit_v5_2_1.md | v5.2.1 | 内容无变化，沿用 |
| BPU_RAS_Native_Operation_Inventory.md | v5.2.1 | 内容无变化，沿用 |
| BPU_Fetch_Consumption_Audit_v5_2_1.md | v5.2.1 | 内容无变化，沿用 |

## 关键 SHA256

- ras.cc：`6b0575b1d12df626cd7b905db3791650861f60bf9cf53e81a613f885e433ddd5`
- gem5 二进制：`776358ac8a50332c15408539787c7554512500ab689dfca9324ccdfbdb283f66`
- M004_RAS_observation.patch：`79cff2931805517e012386cdeeb9f1c9e81eac13de3e22b18e6a4f2658506e36`
- 上游权威包 v5.2.1：`9bf40bacffa186e5439f5cdfe7ab0a72eeace04cd347b72d836c9e02b69536ac`

## 历史版本（不重复打包）

v1–v5.2.1 历史 ZIP 保留在服务器 `deliverables/`，不重复打包进 v5.2.2。历史审计文件
归入 `05_validation/historical/` 并标注 SUPERSEDED（见 `SUPERSEDED_INDEX.md`）。