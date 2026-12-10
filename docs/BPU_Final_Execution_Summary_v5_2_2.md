# BPU 最终执行总结 (v5.2.2)

## 范围

v5.2.2 是 BPU 单元**最后一次交付修正与正式冻结**。**未重新执行任何实验
（`experiment_rerun_count = 0`）**，未重编译 gem5（`gem5_rebuild_count = 0`），未修改
任何 C++ 故障注入源码（`source_cpp_modification_count = 0`）。本轮只修正审计脚本、
补齐 RAS divergence 逐事件输出、更新复现报告、整理历史审计文件并规范最终交付包。

## 相对 v5.2.1 的变更

1. **逐事件 divergence 输出**：`validate_ras_divergence.py` 从"只保存数量"改为
   输出**每一条** `ras_sidecar_divergence` 事件（131 条）为独立 JSON/CSV 记录，
   一条 divergence 对应一条记录，含 §3.2 全部字段。
2. **分类对齐 §3.6 体系**：每事件 `divergence_type =
   LOGICAL_ENTRY_TRACKING_DIVERGENCE`；`correlation_status = SOURCE_INFERRED`；
   `evidence_level = TRACE_DIRECT`。
3. **脚本默认路径修正**：`rebuild_m004_ras_audit.py` 与 `validate_ras_divergence.py`
   的默认输入/输出路径改为基于脚本位置解析（`<package>/03_raw_data` 与
   `<package>/05_validation`），不再依赖 `round3`/`round4` 或任何服务器绝对路径。
4. **M004 复现报告更新**：`M004_RAS_Audit_Reproduction_Test_v5_2_2.md` 记录 v5.2.2
   实际复现过程与证据，不再引用 v5.2 旧 ZIP。
5. **历史审计文件整理**：`05_validation/historical/` 归档 v5_1 / v5_2 / v5_2_1，
   并生成 `SUPERSEDED_INDEX.md`，权威文件统一 `*_v5_2_2.{json,csv}`。

## 六项结论

| 维度 | 结论 |
|---|---|
| 1. 实验完成 | ✅ 72 Fault / 24 Control / 24 Count-only / 3 BLOCKED |
| 2. 72 Fault 传播证据 | ✅ 72 COMPLETE_CHAIN（fetch 严格因果链），0 TRACE_INCOMPLETE |
| 3. 5 上下文 × 3 时机 | ✅ 满足冻结设计（C01/C02/C04/C05 × T01/T02/T03；C03 设计冲突 BLOCKED）|
| 4. M004 目标 entry 12/12 | ✅ FULL_PAIRED（C05-T01 spec pop→restore→re-pop 证据完整）|
| 5. Native/Sidecar 全栈一致 | ❌ 不成立（native usedEntries +1，empty-pop 观测 + restore 源码推断，未 trace-linked）|
| 6. 未覆盖源码边界 | ⚠️ correction pop 空 pop 错位边界（未触发，源码级，不宣称已验证安全）|

## 最终矩阵（冻结）

| 类型 | 候选 | 有效 | BLOCKED |
|---|---:|---:|---:|
| Fault | 75 | 72 | 3 |
| Control | 25 | 24 | 1 |
| Count-only | 25 | 24 | 1 |

M004-C03 保持 `BLOCKED_DESIGN_CONFLICT`（3 个：Fault/Control/Count-only）。

## 可复现性

- M004 身份审计：可从最终 ZIP 独立重建（脚本只读 `03_raw_data/faults`）。
- RAS divergence 逐事件审计：可从最终 ZIP 独立重建（131 条事件）。
- 72 Fault Fetch 审计：可从最终 ZIP 独立重建。
- 三个脚本均不访问 round3/round4 临时目录、不依赖服务器绝对路径、不重编译 gem5。

## 冻结声明

本轮完成后正式冻结 BPU 实验数据和代码。`experiment_rerun_count = 0`、
`gem5_rebuild_count = 0`、`source_cpp_modification_count = 0`。
