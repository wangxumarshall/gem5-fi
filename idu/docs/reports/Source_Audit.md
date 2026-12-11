# IDU 五模型故障注入 — 源码与环境审计（P0）

日期：2026-12-10
实验根目录：`/home/sdc/gem5-fi-IDU`
方案依据：`inputs/gem5-fi-IDU-Final-Paper-Experiment-Plan.xlsx`（DESIGN_FROZEN_FOR_IMPLEMENTATION）

## 1. 环境

| 项 | 值 |
|---|---|
| 主机 | `cathelper-k8s-worker2`，Linux 5.10.0-60.139.0.166.oe2203.aarch64 |
| 架构 | aarch64（本机原生） |
| CPU/内存 | 96 核 / 313 GiB |
| 编译器 | GCC 10.3.1（gem5 提示非官方支持版本，可编译） |
| Python（gem5 嵌入） | 3.11.9（`/opt/python3.11`；必须，见 §4） |
| gem5 版本 | 25.1.0.1 |
| 构建目标 | `build/ARM/gem5.opt` |
| 构建命令 | `PYTHON_CONFIG=/opt/python3.11/bin/python3.11-config PATH=/opt/python3.11/bin:$PATH scons build/ARM/gem5.opt -j64` |
| Workload 工具链 | `aarch64-linux-gnu-gcc`（静态、无 libc）/ 原生 `objdump`、`nm` |

## 2. 代码版本与目标 commit

- 实验仓库为单一 git 仓库，gem5 源码以目录形式纳入；仓库 HEAD：
  `8207c7c6ca1282097e892a0e15e09950d6ce2855`
  （提交信息：`IDU: gem5 base 226778cf + CHAOSIDUFI 5-model injector (M001-M005) + hooks`）。
- Excel 冻结的目标 commit：`226778cf7d71e5cd47c8153fe7ef4eeabf82b858`
  （`fix/0202-six-chain-20261026`）。
- **UNOBSERVED**：由于 gem5 源码以单次 squash 提交纳入本仓库，无法用 git 元数据独立证明其树等于
  `226778cf`。本审计改用“源码锚点逐条比对”作为可执行验证，结果见 §3：Excel 记录的
  `decodeAddSub`、`AddXSReg`、`MicroAddXiUop`、`Unknown64`、`UndefinedInstruction`、
  `Commit::commitHead` 等锚点行号与当前树逐条吻合（差异均可用本单元新增的 CHAOS 注释/Include 解释）。
  该差异已记录，未修改任何冻结故障语义。

## 3. Excel Hook 锚点 vs 实际源码

| ID | Excel 锚点 | 实际（当前树） | 判定 |
|---|---|---|---|
| SRC01 | `aarch64.isa` L2206–2229，L2223 AddXSReg | `decodeAddSub` @2206；`new AddXSReg` @2223；`new SubXSReg` @2227 | 吻合 |
| SRC02 | `fetch.cc` L1247 解码后 / L1293 buildInst 前 | `dec_ptr->decode` @1248；`buildInst` @1308 | 语义吻合；+1/+15 行偏移由 CHAOS 注释与 Hook 导致 |
| SRC03 | `macromem.cc` L323–328, L356–368；L357–358 MicroAddXiUop imm | `MicroAddXiUop(machInst, rn, post ? rn : Ureg0, post ? imm : 0)` @357 | 吻合 |
| SRC04 | `decode.cc` L676–705，L696 发布前 | `toRename->insts[toRenameIndex]` @703，Hook 紧邻其前 | 吻合（+7 行偏移） |
| SRC06/07 | `decoder.hh` L177–190；`decoder.cc` L188–210 | `decodeChaos` @decoder.hh:184；`decodeInst` 原始解析路径 | 吻合 |
| SRC08 | `static_inst.hh` L227–235 | `StaticInst::setSrcRegIdx` @232 | 吻合 |
| SRC09 | `rename.cc` L1109–1121 | `Rename::renameSrcRegs` @1115 | 吻合 |
| SRC13/14 | `dyn_inst.hh` L582–584, 662；`rename.cc` L716–734, 1519–1534 | `setSerializeBefore()` @dyn_inst.hh:662；SerializeStall 进入 @rename.cc:729，释放 @1512 | 吻合 |
| SRC15/16 | `aarch64.isa` L536 NOP；`misc64.isa` L182–189 Unknown64 | NOP 由 hint decode 生成；`unknown64Iop` @misc64.isa:185（`IsInvalid`，execute 返回 `UndefinedInstruction`） | 吻合 |
| SRC17 | `faults.cc` L770–790 | `UndefinedInstruction::invoke` @770 | 吻合 |
| SRC18 | `commit.cc` L1175, 1208–1243 | `if (inst_fault != NoFault)` @1209，精确 trap 路径 | 吻合 |

### 3.1 实现与 Excel “位置”的差异（不改变冻结故障操作）

Excel 记录的是“语义位置/可插入点”，实现统一放在 **fetch 解码产物发布边界**，以保证：
(a) 只作用于目标动态实例；(b) 不触碰共享 `defaultCache` / 共享 `StaticInst` / 共享宏 uop。
逐模型：

- **M001**：未修改生成的 ISA 解析器，而是在 `Fetch::fetch` 解码后、`buildInst` 前，用原始 `ExtMachInst`
  与解析出的 `rd/rn/rm/imm6/shiftType` 直接构造私有 `SubXSReg`（原字不变、`S=0` 非 Cc 形式）。
  语义等价于 `decodeAddSub` 在 L2223 选择 `SubXSReg` 叶，且天然不进入共享缓存。
- **M002**：对原始字调用 `Decoder::decodeChaos`（绕过缓存）生成私有 `AddXSReg`，再把真实 Rn 源槽
  `X11` 改为 `X13`；RAT/PRF 不被修改。
- **M003**：对原始宏字仅将 `imm7` LSB（bit 15）加 1，`imm7` 以 8 缩放，因此写回立即数 `d -> d+8`；
  用 `decodeChaos` 生成私有宏实例。**后索引 LDP 的 `MicroLdPair` 使用基址 + 0 访问**（`macromem.cc:341-345`），
  写回 uop 使用 `post ? imm : 0`（`:357`），因此该位翻转只影响写回 uop，两个载荷与 EA 不变；
  宏 uop 数量/顺序/first/last/DelayedCommit 亦不变（trace 中以 `macro_structure` 实证）。
- **M004**：在 `Decode::tick` 发布到 `toRename` 前对目标 DynInst 调用 `setSerializeBefore()`；
  `setSerializeBefore()` 置的就是临时位（`isTempSerializeBefore()` 同一位），Rename 走正常
  `SerializeStall → clearSerializeBefore()` 生命周期。
- **M005**：对合法 NOP 的本次私有产物直接构造 `Unknown64`（`IsInvalid`，execute 返回
  `UndefinedInstruction`），仅在 ARM FS EL1 运行。

### 3.2 其它 mutator / 干扰源

- `src/cpu/o3/` 下存在多个既有 CHAOS 单元（`CHAOSDecode`、`CHAOSExec`、`CHAOSFPU`、
  `CHAOSAddrPath`、`CHAOSPropagation`、`CHAOSCommitTrace`、`CHAOSRenameMap` 等）。
- 本实验的两份配置只实例化 `CHAOSIDUFI`；`o3::CPU` 中这些指针默认均为 `nullptr`
  （`cpu.hh:502-550`），因此不会产生随机或额外的 decoder/执行/提交变异。
- 未发现随机源：`N/A_DETERMINISTIC`，注入点由固定 `targetPC + raw_word + 合格序号` 决定。

## 4. 构建与工具链问题（已解决）

1. 初次构建失败：
   `CHAOSIDUFI.cc:193/221` 将 `std::shared_ptr<SubXSReg/Unknown64>` 赋给 gem5
   `RefCountingPtr<StaticInst>`（侵入式引用计数）。
   修复：改用 `StaticInstPtr(new SubXSReg(...))` / `StaticInstPtr(new Unknown64(...))`。
2. gem5 首次链接到宿主 Python 3.8，而 `gem5.components` 的 `Simulator` 使用 PEP 604
   类型联合（需 ≥3.10），运行期报 `TypeError: unsupported operand type(s) for |`。
   修复：用 `/opt/python3.11` 重新配置并构建（见 §1 构建命令）。
3. 既有构建告警：无 protobuf/capstone/PNG/HDF5/tcmalloc，不影响本实验。

## 5. Workload 与冻结目标 PC（objdump/nm 实测）

目标 ADD 字：`0x8b0c016a`（`add x10, x11, x12`）；目标 NOP 字：`0xd503201f`。

| Model | Context | 目标 PC | 说明 |
|---|---|---|---|
| M001 | C01/C02/C03/C04/C05 | 0x40015c / 0x40018c / 0x4001b8 / 0x4001ec / 0x40022c | SE, `idu_add_leaf` |
| M002 | C01/C02/C03/C04/C05 | 0x400160 / 0x400194 / 0x4001c4 / 0x4001fc / 0x40023c | SE, `idu_src_desc` |
| M003 | C01/C02/C03/C04/C05 | 0x400160 / 0x400190 / 0x4001c0 / 0x4001f4 / 0x400238 | SE, `idu_ldp_wb`；LDP 字 C01 `0xa8c12d2a`(d=16) … C05 `0xa8fe2d2a`(d=-32) |
| M004 | C01/C02/C03/C04/C05 | 0x400180 / 0x4001dc / 0x400228 / 0x400284 / 0x4002e0 | SE, `idu_serialize`；目标前含冷 DRAM load 旧指令链 |
| M005 | C01/C02/C03/C04/C05 | 0x800017e0 / 0x800017f4 / 0x800017f0 / 0x800017f4 / 0x800017ec | ARM FS, `idu_false_unknown_C0X`，VBAR_EL1=0x80001000，向量入口 0x80001784 |

每个 context 内目标动态执行 5 次（M005 为 3 次），用于 N≥3 资格事件与 T01/T02/T03 分位注入。
SE workload 把每次迭代的消费者结果累加到 X19，最终输出 5 次累加值；这样单次注入不会在循环结束时被后续迭代覆盖，
从而让软件 Oracle 能保留错误。该累加只影响 Oracle 汇聚，不改变目标指令/上下文语义。
M001/M002/M003/M005 的 N 只计入“实际退休”的合格动态实例（`eligible_retired`）；M004 按冻结的发布事件定义，只计入发布时 ROB 中确有在途旧 DynInst（`older_rob_entries>0`）的 `decode_publish` 事件。

## 6. 结论

- 源码/API 与 Excel 冻结设计一致；实现位置统一在 fetch 发布边界，符合“私有译码产物、无共享污染”约束。
- 无其它 mutator 干扰；确定性固定目标。
- 已修复构建与 Python 版本问题，具备进入 P1 资格预检的条件。
- 未决/需在证据中标注：目标 commit 的 git 哈希无法独立复核（UNOBSERVED），以行级锚点比对替代。
