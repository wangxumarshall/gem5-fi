# Trace 覆盖报告（原始因果证据）

所有计数来自 `experiments/<Model>/<Ctx>/<Timing>/fault/trace.jsonl`；缺失的因果边不推断，只报告为 UNOBSERVED。

## 每模型关键边覆盖（15 个正式样本）

| Model | inject=1 | target retire | consumer edge | consumer retire | WAW cover | squash | stall | commit fault | trap | macro uops | uop retire |
|---|---|---|---|---|---|---|---|---|---|---|---|
| M001 | 15 | 15 | 12 | 12 | 14 | 0 | 0 | 0 | 0 | 0 | 0 |
| M002 | 15 | 15 | 12 | 12 | 15 | 0 | 0 | 0 | 0 | 0 | 0 |
| M003 | 15 | 15 | 12 | 12 | 15 | 0 | 0 | 0 | 0 | 15 | 15 |
| M004 | 15 | 11 | 0 | 0 | 0 | 4 | 11 | 0 | 0 | 0 | 0 |
| M005 | 15 | 0 | 0 | 0 | 0 | 15 | 0 | 15 | 15 | 0 | 0 |

## 逐样本覆盖

| Model | Ctx | Timing | inject | target retire | consumers | squash | older@stall |
|---|---|---|---|---|---|---|---|
| M001 | C01 | T01 | 1 | True | 51 | False | None |
| M001 | C01 | T02 | 1 | True | 130 | False | None |
| M001 | C01 | T03 | 1 | True | 133 | False | None |
| M001 | C02 | T01 | 1 | True | 51 | False | None |
| M001 | C02 | T02 | 1 | True | 130 | False | None |
| M001 | C02 | T03 | 1 | True | 133 | False | None |
| M001 | C03 | T01 | 1 | True | 0 | False | None |
| M001 | C03 | T02 | 1 | True | 0 | False | None |
| M001 | C03 | T03 | 1 | True | 0 | False | None |
| M001 | C04 | T01 | 1 | True | 16 | False | None |
| M001 | C04 | T02 | 1 | True | 34 | False | None |
| M001 | C04 | T03 | 1 | True | 84 | False | None |
| M001 | C05 | T01 | 1 | True | 73 | False | None |
| M001 | C05 | T02 | 1 | True | 143 | False | None |
| M001 | C05 | T03 | 1 | True | 135 | False | None |
| M002 | C01 | T01 | 1 | True | 53 | False | None |
| M002 | C01 | T02 | 1 | True | 136 | False | None |
| M002 | C01 | T03 | 1 | True | 144 | False | None |
| M002 | C02 | T01 | 1 | True | 57 | False | None |
| M002 | C02 | T02 | 1 | True | 147 | False | None |
| M002 | C02 | T03 | 1 | True | 155 | False | None |
| M002 | C03 | T01 | 1 | True | 0 | False | None |
| M002 | C03 | T02 | 1 | True | 0 | False | None |
| M002 | C03 | T03 | 1 | True | 0 | False | None |
| M002 | C04 | T01 | 1 | True | 18 | False | None |
| M002 | C04 | T02 | 1 | True | 55 | False | None |
| M002 | C04 | T03 | 1 | True | 134 | False | None |
| M002 | C05 | T01 | 1 | True | 61 | False | None |
| M002 | C05 | T02 | 1 | True | 138 | False | None |
| M002 | C05 | T03 | 1 | True | 145 | False | None |
| M003 | C01 | T01 | 1 | True | 49 | False | None |
| M003 | C01 | T02 | 1 | True | 124 | False | None |
| M003 | C01 | T03 | 1 | True | 128 | False | None |
| M003 | C02 | T01 | 1 | True | 61 | False | None |
| M003 | C02 | T02 | 1 | True | 158 | False | None |
| M003 | C02 | T03 | 1 | True | 166 | False | None |
| M003 | C03 | T01 | 1 | True | 0 | False | None |
| M003 | C03 | T02 | 1 | True | 0 | False | None |
| M003 | C03 | T03 | 1 | True | 0 | False | None |
| M003 | C04 | T01 | 1 | True | 19 | False | None |
| M003 | C04 | T02 | 1 | True | 55 | False | None |
| M003 | C04 | T03 | 1 | True | 122 | False | None |
| M003 | C05 | T01 | 1 | True | 9 | False | None |
| M003 | C05 | T02 | 1 | True | 9 | False | None |
| M003 | C05 | T03 | 1 | True | 161 | False | None |
| M004 | C01 | T01 | 1 | True | 0 | False | 18 |
| M004 | C01 | T02 | 1 | True | 0 | False | 56 |
| M004 | C01 | T03 | 1 | True | 0 | False | 132 |
| M004 | C02 | T01 | 1 | False | 0 | True | 67 |
| M004 | C02 | T02 | 1 | False | 0 | True | 31 |
| M004 | C02 | T03 | 1 | True | 0 | False | 86 |
| M004 | C03 | T01 | 1 | True | 0 | False | 9 |
| M004 | C03 | T02 | 1 | True | 0 | False | 24 |
| M004 | C03 | T03 | 1 | True | 0 | False | 54 |
| M004 | C04 | T01 | 1 | False | 0 | True | 8 |
| M004 | C04 | T02 | 1 | False | 0 | True | 58 |
| M004 | C04 | T03 | 1 | True | 0 | False | 70 |
| M004 | C05 | T01 | 1 | True | 0 | False | 35 |
| M004 | C05 | T02 | 1 | True | 0 | False | 75 |
| M004 | C05 | T03 | 1 | True | 0 | False | 155 |
| M005 | C01 | T01 | 1 | False | 0 | True | None |
| M005 | C01 | T02 | 1 | False | 0 | True | None |
| M005 | C01 | T03 | 1 | False | 0 | True | None |
| M005 | C02 | T01 | 1 | False | 0 | True | None |
| M005 | C02 | T02 | 1 | False | 0 | True | None |
| M005 | C02 | T03 | 1 | False | 0 | True | None |
| M005 | C03 | T01 | 1 | False | 0 | True | None |
| M005 | C03 | T02 | 1 | False | 0 | True | None |
| M005 | C03 | T03 | 1 | False | 0 | True | None |
| M005 | C04 | T01 | 1 | False | 0 | True | None |
| M005 | C04 | T02 | 1 | False | 0 | True | None |
| M005 | C04 | T03 | 1 | False | 0 | True | None |
| M005 | C05 | T01 | 1 | False | 0 | True | None |
| M005 | C05 | T02 | 1 | False | 0 | True | None |
| M005 | C05 | T03 | 1 | False | 0 | True | None |

## 各模型专属证据字段

**M001**：`inject.normal_leaf=add`、`inject.actual_leaf=sub`、`orig_inst_ptr/repl_inst_ptr`、`cache_bypassed=true`、`construction=direct_ctor`、`rd/rn/rm/shift`、`rename_target` 的物理标签、`consumer_rename` 链、`retire.dst0_value`、`overwrite_waw`。

**M002**：`inject.decoded_rn=11`、`mutated_src_slot`、`mutated_src_arch=13`、`rename_rat` 中 src 架构 13 与其 RAT 物理标签、消费者链的 arch/phys、`retire` 的目的物理值与源值、`overwrite_waw`。RAT/PRF 未被注入（无对应事件）。

**M003**：`fault_macro_structure.uop_count=2`（`ldp_uop` + `addxi_uop`）、`uop_build` 的 first/last/delayed_commit、`inject.wb_imm_before/after`、`retire`（load uop：X10/X11 载荷、旧 X9）、`target_uop_retire`（addxi：X9 old→new，差值 d+8）、`consumer_rename/consumer_retire`（DELTA）。

**M004**：`decode_publish`（含 older_rob_entries、eligible）、`inject`（serialize_before_before/after）、`rename_serialize_enter`（older ROB、ROB 非空、temporary=true）、`rename_serialize_exit`（duration）、同 seq `retire`、Control 同结果。

**M005**：`inject`（normal NOP→Unknown64、is_invalid）、`commit_fault`（Undefined Instruction、precise）、`trap_taken`（vector_pc、ESR_EL1、EC/ISS、ELR_EL1、VBAR_EL1、SPSR_EL1、EL）、Guest UART Oracle（handler_count、continuation_count、ESR/ELR/SPSR、END marker）、trap 后 squash（after_precise_fault=true）。

## UNOBSERVED / 解释边界

1. `defaultCache` 成员查询：未提供逐对象缓存查询 API。证据为直接私有构造（`construction=direct_ctor` / `decodeChaos_private`）且后续同字 ADD/NOP 仍按正常叶/正常 NOP 译码（`normal_macro_structure`、count-only `normal_leaf`）。
2. 执行单元“读操作数瞬间值”：未在 IEU 内部插桩。使用 Rename 时的 PRF 标签与退休目的值，以及消费者退休值构成因果链；不推断未记录的中间值。
3. M003 写回 uop 的立即数字段：`MicroAddXiUop` 未导出 imm 取值；以 `imm7` bit15 编码差（d→d+8）与 addxi uop 退休 X9 差值（实测 +8）相互印证。
4. M004 自然背压与注入串行化的分离：以 `older_rob_entries`、`rob_empty` 与 stall 时长记录；Control 不进入 SerializeStall。
5. M005 ERET 指令本身未单独插桩；Guest handler 的 continuation_count=3 与END marker 证明 ELR+4/ERET 成功续行。
