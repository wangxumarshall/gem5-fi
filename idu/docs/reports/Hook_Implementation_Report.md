# Hook 实现报告（P2）

## 1. 组件与文件

新增 SimObject：`gem5/src/cpu/o3/CHAOSIDU/`
- `CHAOSIDU.py`：参数（cpu / mutationEnabled / model / sampleRunID / contextID / timingID / targetOrdinal / targetPC / traceFile）。
- `CHAOSIDUFI.hh/.cc`：单次定向注入 + 因果 Trace。
- `SConscript`：注册 SimObject 与 `CHAOSIDUFI` debug flag。

修改的 O3 文件：

| 文件 | Hook | 行（当前树） |
|---|---|---|
| `fetch.cc` | `maybeInject`（解码后、`buildInst` 前）；`noteBuildInst`（DynInst seq 关联/宏 uop 枚举） | 1274 / 1324 |
| `decode.cc` | `maybeSerializeBefore`（发布到 `toRename` 前） | 698 |
| `rename.cc` | `noteRenameSerialize`（SerializeStall 进入/退出）；`noteRename`（RAT/消费者边/覆盖） | 735, 1547 / 768 |
| `commit.cc` | `noteCommitFault` / `noteTrapTaken` / `noteCommitRetire` | 1227 / 1256 / 1319 |
| `rob.cc` | `noteRobSquash`（目标位于 squash 区间且未退休） | 495 |
| `cpu.hh` | `CHAOSIDUFI *chaosIDU` 指针与 `setChaosIDU()`（已包含在实验仓库提交 `8207c7c`） | 96, 538–539 |

所有 hook 在未配置注入器（`chaosIDU == nullptr`）时为零开销空检查。

## 2. 五个模型的实现

### M001 — ADD 译码叶错选为 SUB
- 命中条件：`raw_word == 0x8b0c016a`、目标 PC、非 macroop。
- 故障操作：在 fetch 解码后，用原始 `ExtMachInst` 与解析出的
  `rd/rn/rm/imm6/shiftType` **直接构造私有 `SubXSReg`**（`S=0` 的 Cc 形式不选用）。
- 共享对象：`defaultCache` 与共享 `StaticInst` 均未写入；后续同字 ADD 仍选择 `AddXSReg`。
- 专属证据：`normal_leaf=add`、`actual_leaf=sub`、`orig_inst_ptr/repl_inst_ptr`、
  `construction=direct_ctor`、`cache_bypassed=true`、`rd/rn/rm/shift`、目标/消费者退休值。

### M002 — 架构源 Rn X11→X13
- 命中条件：同 M001 的目标字/PC。
- 故障操作：`Decoder::decodeChaos` 生成私有 `AddXSReg`，定位真实 Rn 源槽
  （架构索引 11），`setSrcRegIdx(slot, X13)`。
- 边界：RAT、PRF、物理寄存器初值均不修改；Rename 按收到的架构号正常查表。
- 专属证据：`decoded_rn=11`、`mutated_src_slot`、`mutated_src_arch=13`、
  `rename_rat`（架构 13 对应的物理标签/值）、消费者链、退休目的值。

### M003 — 后索引 LDP 写回 uop 立即数 d→d+8
- 命中条件：目标 PC 的 post-index load/store pair 宏（`bits[24:23]==0b01`）。
- 故障操作：复制 `ExtMachInst` 并将 `imm7` LSB（bit 15）+1；由于 `imm7` 以 8 缩放，
  写回立即数变为 `d+8`；再经 `decodeChaos` 生成私有宏实例。
- 结构保持：后索引 LDP 的 `MicroLdPair` 使用基址+0（`macromem.cc:341-345`），
  写回 uop 才使用 `imm`（`macromem.cc:357`）；宏 uop 数/顺序/first/last/DelayedCommit
  在 Trace 的 `fault_macro_structure` 与 `uop_build` 中逐项记录。
- 专属证据：`wb_imm_before/after`、`mutated_word`、load uop 退休的 X10/X11 载荷与旧 X9、
  addxi uop 退休的 X9 old→new、消费者 `DELTA=X9_after−X9_before`。

### M004 — Decode 错发 SerializeBefore
- 命中条件：目标字/PC、未 squash、原 `SerializeBefore=false`，且发布时
  `o3ROB().numInstsInROB > 0`（冻结“旧指令在途”条件）。
- 故障操作：对目标 `DynInst` 调用 `setSerializeBefore()`（临时位）；
  Rename 正常进入 `SerializeStall`，ROB 排空后 `clearSerializeBefore()` 并释放同一 DynInst。
- 专属证据：`decode_publish`（ordinal、older_rob、rob_empty）、`inject`
  （before/after）、`rename_serialize_enter`（older_rob、temporary）、
  `rename_serialize_exit`（duration、release tick）、同 seq 退休。

### M005 — 合法 NOP 错判为 Unknown64（ARM FS EL1）
- 命中条件：`raw_word == 0xd503201f`、目标 PC、EL1 FS。
- 故障操作：构造私有 `Unknown64`（`IsInvalid`；execute 返回 `UndefinedInstruction`）。
- 专属证据：`commit_fault`（fault 名称、precise）、`trap_taken`
  （vector PC、ESR_EL1/EC/ISS、ELR_EL1、VBAR_EL1、SPSR_EL1/EL），
  以及 Guest UART Oracle（handler_count、continuation_count、ESR/ELR/SPSR、END）。
- 不使用 SE 模式；SE 下的未知指令 panic 不作为实验终态。

## 3. Trace 事件与因果键

公共键：`event_id / parent_event_id / type / model / context / timing / sample /
tick / pc / seq / raw_word`。

| 事件 | 含义 |
|---|---|
| `run_start` | 运行配置与目标身份 |
| `eligible` / `eligible_built` | 目标 decode 事件及其 DynInst seq（decode 序） |
| `eligible_qualified` | 该 DynInst 到达 Rename |
| `eligible_retired` | 该 DynInst 实际退休（严格合格） |
| `decode_publish` | M004 发布事件（eligible 标志、older ROB） |
| `inject` | 唯一一次注入及模型专属首差字段 |
| `inst_built` / `uop_build` | 目标 DynInst / 宏 uop seq 与结构 |
| `normal_macro_structure` / `fault_macro_structure` | 正常/故障宏展开对照 |
| `rename_target` / `rename_rat` | 目标 Rename、架构→物理映射、PRF 当前值 |
| `consumer_rename` / `consumer_retire` | 目标结果的下游消费者（按物理版本+架构号匹配） |
| `overwrite_waw` | 更年轻写者在不读取错误版本的情况下覆盖（Mask/纠正证据） |
| `retire` / `target_uop_retire` | 目标/uop 退休及目的物理值 |
| `commit_fault` / `trap_taken` | 精确异常交付与实际 ESR/ELR/VBAR/向量 |
| `squash` | 目标在提交前被 squash（附 squash 边界 seq） |

数据传播采用“物理寄存器 + 架构号”双重匹配，并以同架构 WAW 结束分支；
退休时不清除 taint，以覆盖“生产者已退休、消费者稍后才 Rename”的真实流水线情形。

## 4. 合格事件与分位

- M001/M002/M003/M005：N = `eligible_retired` 数量（严格退休）。
- M004：N = `decode_publish.eligible=true` 数量（发布时 older ROB>0）。
- `T01/T02/T03 = ceil(0.1N / 0.5N / 0.9N)`，映射到对应 decode ordinal。
- 注入器在 `eligibleCount == targetOrdinal` 时执行且只执行一次。

## 5. Workload / Oracle 设计

- SE：AArch64 静态 ELF；每个 context 循环目标 N=5 次，将每次消费者结果累加到 X19
  后输出 `RESULT=0x...`。累加保证单次注入不会被后续迭代覆盖。
- M004：在目标前加入**冷 DRAM load + 依赖 ALU** 的旧指令链，确保 Rename 的
  SerializeStall 有真实旧 ROB 状态可排空；数据 Oracle 不变。
- M005：ARM FS 裸机；EL3→EL1h，安装 VBAR_EL1=0x80001000 与同步向量，
  handler 记录 ESR/ELR/SPSR、`ELR+=4`、ERET；NOP 循环 N=3，
  输出 `IDU_M005_RESULT ... IDU_M005_END`，UART EOT 结束仿真。
- DAIF 保持屏蔽（同步异常不受影响，避免异步异常竞争）。

## 6. 构建

```bash
cd /home/sdc/gem5-fi-IDU/gem5
PYTHON_CONFIG=/opt/python3.11/bin/python3.11-config \
  PATH=/opt/python3.11/bin:$PATH scons build/ARM/gem5.opt -j64
```

修复：
1. `RefCountingPtr<StaticInst>` 不接受 `std::shared_ptr` → 改 `StaticInstPtr(new ...)`。
2. gem5 嵌入 Python 3.8 与 components API 不兼容 → 用 Python 3.11 重建。
3. 物理寄存器值读取只对 `IntRegClass` 执行（避免非整数/无效哨兵导致 panic），
   其余记为 `UNOBSERVED_NON_INT`。

## 7. 已知边界（UNOBSERVED）

- `defaultCache` 无逐对象查询 API：以直接私有构造 + 后续同字实例正常译码为证据。
- 执行单元读操作数瞬间值未插桩：以 Rename 物理标签 + 目标/消费者退休值形成因果链。
- M003 写回 uop 的 imm 字段未导出：以编码差（bit15）与 X9 退休差值相互印证。
- M005 ERET 指令本身未插桩：以 Guest continuation_count 与 END marker 证明。
