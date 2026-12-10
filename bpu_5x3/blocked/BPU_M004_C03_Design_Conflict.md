# M004-C03 设计冲突审计报告

## 1. 冲突定位

Excel Sheet 17 `Context_5x5` 中 M004-C03 行存在内部冲突。

### 1.1 ContextObjective（研究目标）

> 错误 entry 被 push，但配对 RET 在消费前因合法 squash/rollback 或调用路径未走到
> 而被清理/不消费；明确区分故障已写入与预测未消费。

### 1.2 BPU_SpecificExecutionSequence（执行序列）

> Fault push GOOD→ALT→调用路径取消/分支恢复→RAS rollback/entry discard→
> 目标 RET 未 pop；若实际未发生 rollback 则不能假定被掩蔽。

### 1.3 FrozenEligiblePredicate（资格条件，M004 全部上下文共用）

> 目标 BL 在正确路径且 RAS push 实际执行；栈未溢出；**目标 push entry 与唯一配对
> RET pop 可通过 call_seq/slot/generation 关联**；GOOD/ALT 均为合法 continuation，
> 实际 X30=GOOD。

## 2. 冲突点

Objective/Sequence 要求 **目标 RET 不发生 pop**（"目标 RET 未 pop"、entry 被
rollback/discard），而 EligibleEventPredicate 要求 **目标 push entry 与唯一配对
RET pop 关联**（即必须存在一个配对 RET pop 消费该 entry）。

二者无法同时成立：一个合格的 C03 事件要么"有唯一配对 RET pop"（满足 predicate），
要么"目标 RET 未 pop"（满足 objective），不可能既 pop 又不 pop。

## 3. 两种可能解释及其影响

| 解释 | 含义 | 对矩阵影响 |
|---|---|---|
| A. Objective 优先 | C03 的合格事件是"push 发生且被 rollback/discard、无 RET pop"；此时 predicate 的"唯一配对 RET pop"应解读为"若存在 RET 则须唯一配对，但 C03 场景下无 RET"。 | C03 可执行，但终态为 INJECTION_NOT_ACTIVATED（故障写入未消费），不计 PREDICTION_RECOVERED。需修改/放宽 predicate 的 RET pop 条款。 |
| B. Predicate 优先 | C03 必须满足"有唯一配对 RET pop"；则 C03 与 C01/C02/C04 无本质区别（都是 push→pop→恢复），无法表达"未消费"语义。 | C03 与设计目标自相矛盾，应标记 BLOCKED，等研究者确认。 |

## 4. 本轮处理（不修改 Excel、不自行放宽资格）

按任务要求，未经用户确认前：

- **M004-C03 不宣称通过正式资格门槛。**
- **3 个 Timing（T01/T02/T03）在 75 Fault 矩阵中标记 `BLOCKED_DESIGN_CONFLICT`，不计入有效样本。**
- count-only 与 Control 仍保留（作为历史/补充诊断证据），但不作为正式合格样本。
- 不伪造 RET pop、不把未消费判为 PREDICTION_RECOVERED、不擅自改成普通嵌套 BL/RET。

## 5. 结论

M004-C03 因 Excel 内部 Objective 与 EligibleEventPredicate 冲突，本轮按
`BLOCKED_DESIGN_CONFLICT` 处理，待研究者裁决解释 A/B 后再决定是否纳入正式矩阵。
其余 24 个 Model×Context 不受影响。