# BPU M004 RAS Native/Sidecar Divergence 分析 (v5.2.2)

## 1. 逐事件输出（本版新增）

v5.2.2 起，`validate_ras_divergence.py` 输出**每一条** `ras_sidecar_divergence` 事件
为独立 JSON/CSV 记录（一条 divergence 对应一条 JSON 记录和一条 CSV 记录），不再只保存
汇总数量。

- 全部 divergence 事件：**131 条**（C05-T01=43、C05-T02=44、C05-T03=44，回归一致；
  C01/C02/C04 无 `ras_sidecar_divergence` 事件，为 0）。
- 每条记录包含（§3.2 要求的全部字段）：
  `sample_run_id / model / context / timing / trace_line_no / dyninst_seq / history_id /
  push_id / pc / tick / native_depth / sidecar_depth / depth_delta / divergence_type /
  op / related_empty_pop_seq / related_squash_seq / related_restore_history_id /
  correlation_status / evidence_level`。

示例（C05-T01 第 1 条）：

```json
{"sample_run_id":"BPU-M004-C05-T01-F-R5","model":"M004","context":"C05","timing":"T01",
 "trace_line_no":139,"dyninst_seq":95,"history_id":null,"push_id":null,"pc":"0x4002e8",
 "tick":315000,"native_depth":2,"sidecar_depth":1,"depth_delta":1,
 "divergence_type":"LOGICAL_ENTRY_TRACKING_DIVERGENCE","op":"push",
 "related_empty_pop_seq":65,"related_squash_seq":null,"related_restore_history_id":null,
 "correlation_status":"SOURCE_INFERRED","evidence_level":"TRACE_DIRECT"}
```

## 2. 字段缺失说明（不伪造）

`ras_sidecar_divergence` 事件本身不携带 `history_id` / `push_id`，故保持 null（在输出
JSON 顶层 `missing_fields` 中记录），不猜测补齐，不把 DynInstSeqNum 填入 history_id，
不把 JSONL 行号冒充原生 EventID。

## 3. 分类（§3.6 分类体系）

| 字段 | 取值 | 说明 |
|---|---|---|
| 每事件 `divergence_type` | `LOGICAL_ENTRY_TRACKING_DIVERGENCE` ×131 | 每一条 `ras_sidecar_divergence` 直接记录 sidecar 逻辑深度与 native 深度的差异，属逻辑 entry 追踪与 native 深度分歧 |
| 每事件 `evidence_level` | `TRACE_DIRECT` ×131 | 分歧事件本身是 Trace 直接记录 |
| 每事件 `correlation_status` | `SOURCE_INFERRED` ×131 | 其因果根源（native usedEntries +1）由 `ras.cc::AddrStack::restore()` 源码推断，无 Trace `ras_restore` 事件链接 |
| 每样本 `classification` | C01/C05 `EMPTY_RAS_RETURN_NO_TARGET`；C02/C04 `NONE` | 样本级结论（沿用 v5.2.1） |

**depth_delta 分布**：128 条为 `+1`（native = sidecar + 1），3 条为 `+2`
（native = sidecar + 2，C05 每样本末尾最后一条 `pop`，native=2 / sidecar=0）。两者
同源于空栈 pop 后的 restore 过计数机制，均归入 `LOGICAL_ENTRY_TRACKING_DIVERGENCE`，
未将 `ras_sidecar_divergence` 事件数量当作 overcount 的因果证明。

## 4. Empty-Pop 与 divergence 的关系

`M004_RAS_EmptyPop_Divergence_Correlation_v5_2_2.json` 记录 **11 个** empty-pop（Trace
直接观测的 `provider=NoTarget` RET predict，`pred_taken=false`）：

| 样本 | empty-pop 数 | seq（dyninst） |
|---|---|---|
| C01-T01/T02/T03 | 2 ×3 | 39、48 |
| C05-T01 | 1 | 65 |
| C05-T02/T03 | 2 ×2 | 41、48 |
| C02/C04 | 0 | — |

每个 empty-pop 的 `evidence_level=TRACE_DIRECT`（pop 本身直接观测）；其伴随的
native `usedEntries` +1 restore 机制由 `ras.cc::AddrStack::restore()` 源码推断
（`correlation_status=SOURCE_INFERRED`），**不伪造 restore 事件**。

**关联数量统计（§5.4）**：

- Empty-Pop 事件数量：11。
- 直接 Trace 关联数量（empty-pop → squash/restore trace 链接）：**0**。
- 仅源码推断的关联数量：**11**（全部 empty-pop 的 restore 均属源码推断，无
  `ras_restore` trace 事件）。
- 无法关联的事件数量：**0**（所有 empty-pop 均有源码级机制解释，无未归因事件）。

## 5. 结论

- 目标 entry 身份：12/12 正确。
- native usedEntries +1：empty-pop（Trace 观测）+ restore（源码推断，未 trace-linked）。
- 无 `UNEXPLAINED_DEPTH_DIFFERENCE`；无伪造关联；逐事件可追溯（131 条）。
