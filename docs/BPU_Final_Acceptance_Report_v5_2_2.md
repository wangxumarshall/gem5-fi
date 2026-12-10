# BPU 最终验收报告 (v5.2.2)

## 验收清单

| # | 检查项 | 结果 |
|---|---|---|
| 1 | C01 empty-pop 实际 PC/seq/tick + squash 证据 | ✅ PC=0x400160 `b004_callee: ret`，seq=39/48，tick=198000/199500；无对应 ras_restore（source-inferred）|
| 2 | C05 empty-pop 实际 PC/seq/tick/role + 函数归属 | ✅ PC=0x400230 `b004_c05_callee: ret`，role=target，seq=41/48/65 |
| 3 | C05 empty-pop 是否属非目标 bl-hexdigit | ❌ **否**（是目标 RET，v5.2 归因错误已更正）|
| 4 | empty-pop 是否有 squash/restore 直接 Trace 证据 | ❌ 无（restore 为源码推断，未 trace-linked）|
| 5 | 源码推断 vs Trace 观测区分 | ✅ 四级区分（TRACE_DIRECT / SOURCE_INFERRED / TRACE_AND_SOURCE_CORRELATED / UNLINKED）|
| 6 | 43/44 divergence 分类与原因 | ✅ 每事件 `LOGICAL_ENTRY_TRACKING_DIVERGENCE`；131 条逐事件记录；根因指向空栈 pop restore 机制 |
| 7 | correction pop 边界结论 | ✅ 未触发（corrected=0）+ 源码级边界，不宣称已验证安全 |
| 8 | M004 12 组目标 entry 配对 | ✅ 12/12 FULL_PAIRED |
| 9 | 72 Fault Fetch 独立验证 | ✅ 72 COMPLETE_CHAIN，0 TRACE_INCOMPLETE |
| 10 | divergence 一条=一条记录 | ✅ 131 条 JSON + 131 条 CSV 逐事件记录 |
| 11 | 两个 RAS 脚本独立路径 | ✅ 默认路径基于脚本位置解析，不访问 round3/round4 |
| 12 | 历史审计文件标记 | ✅ `05_validation/historical/` + `SUPERSEDED_INDEX.md` |
| 13 | 72/24/24/3 矩阵冻结 | ✅ |
| 14 | M004-C03 BLOCKED | ✅ 3 个 BLOCKED_DESIGN_CONFLICT |
| 15 | experiment_rerun_count | ✅ 0 |
| 16 | gem5_rebuild_count | ✅ 0 |
| 17 | source_cpp_modification_count | ✅ 0 |
| 18 | ZIP 解压 + SHA256 + zstd | ✅（见复现报告）|

## 诚实声明

- 不把源码推断写成直接观测事实；不把 `ras_sidecar_divergence` 数量当 overcount 因果证明。
- 目标 entry 追踪（PASS）与全栈计数器一致（不成立）分别报告。
- 无 TRACE_INCOMPLETE；无 `UNEXPLAINED_DEPTH_DIFFERENCE`（所有 depth 差异已归因到
  empty-pop → restore 机制）。
- 未为 PASS 隐藏或伪造任何证据；empty-pop 的 restore 无法 trace-linked 时如实标注
  `SOURCE_INFERRED`。