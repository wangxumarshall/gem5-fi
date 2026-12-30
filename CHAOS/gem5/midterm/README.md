# 中期检查 · ARM O3 十三个微架构单元

本分支把 13 个单元接入同一份 [gem5 源码](../src)。[来源清单](sources.json) 记录了 main 和每个单元的完整提交号。合并提交 `ba10a5d0` 以 main 为第一父提交，其余 13 个父提交保留各自的历史。原始材料可用 `git show <提交号>:<路径>` 查阅。

## 从源码开始

以下命令在 AArch64 Linux 的仓库根目录执行。需要可编译 ARM gem5 的 SCons、GCC、Python 开发环境和 zlib。测试程序使用本机 AArch64 GCC。

```bash
cd CHAOS/gem5
python3 -B midterm/test_selector.py
scons -j16 build/ARM/gem5.opt
python3 midterm/smoke.py "$(mktemp -d)/checks"
```

[测试脚本](smoke.py) 只运行仓库中的短程序。每次启动以 60 秒为限。先做无注入基线，再对同一个单元做对照和注入。SE 使用单核 ARM O3、2 GHz、1 GiB、私有 L1/L2。MMU 单独运行 ARM 全系统裸机程序，不加载操作系统或磁盘。测试范围不包含 openGauss、TPC-C、正式实验矩阵和各分支发布时的全部上下文。

## 单独检查一个单元

以下示例使用 IDU 的 M001。目标地址取自本次编译的 ELF。运行目录必须不存在，避免覆盖证据。

```bash
work=$(mktemp -d)
gcc -static -nostdlib midterm/probe.S -o "$work/probe"
pc=$(nm "$work/probe" | awk '$3 == "landing" {print "0x"$1}')
python3 midterm/run.py --cmd "$work/probe" --out "$work/base"
python3 midterm/run.py --cmd "$work/probe" --out "$work/control" --unit IDU --model M001 --pc "$pc"
python3 midterm/run.py --cmd "$work/probe" --out "$work/fault" --unit IDU --model M001 --pc "$pc" --ordinal 1 --inject
```

[统一入口](run.py) 默认选择 `off`，清除子进程继承的七组注入环境变量。选择单元后默认只观察或计数。只有传入 `--inject` 才允许该单元注入。每个目录下的 `selection.json` 保存实际环境变量或 SimObject 参数。`--ordinal` 从 1 开始。各模型的候选事件、目标 PC、地址和处理器配置要求沿用原分支。地址不匹配时可能没有注入，需检查日志。

`--params` 接受 JSON 对象。环境变量型单元使用去掉前缀的名称，例如 RF_WB 的 `'{"PRODUCER_PC":"0x400118"}'`。SimObject 型单元直接使用参数名，例如 LSU 的 `'{"byteOffset":0,"faultMask":1}'`。已由公共选项设置的参数不可重复指定。请用当前 ELF 的符号地址替换示例值。

`smoke.py` 在 IDU 注入前读取 `IDU-control/events.jsonl` 中首个 `eligible_retired`，自动选择能够实际提交的动态实例，并对比控制组与注入组的 `dst0_value`。传入 `--special` 时另跑 `IDU-ord1-masked` 与 `mmu-final-ord1-masked` 两个补充案例，保留原先 ordinal=1 由推测执行或干净重试掩盖故障的对照证据。MMU 汇总新增 `result_consumed`、`architectural_commit`、`corrupted_result_event_id`、`clean_retry_event_id` 等字段；判定只跟踪与损坏 PA 匹配的真实翻译/请求/响应/提交链，不把存在 `fault_id` 或 `commit` 事件本身当作传播。

## 单元与实现

下表路径相对 `src/`。每行列出一条便于检查的路径，源码包含同一单元的其他模型。

| --unit | 关键实现 | 注入或观察位置 | 配置方式 |
|---|---|---|---|
| BPU | [CHAOSBPUFI](../src/cpu/o3/CHAOSBPU/CHAOSBPUFI.cc) | 条件方向、BTB、RAS 和间接目标预测 | CHAOSBPUFI |
| Cache | [cache_fi](../src/mem/cache/cache_fi.cc) | 缓存行、命中响应与标签 | CACHEFI_* |
| Dispatch | [disp_fi](../src/cpu/o3/disp_fi.cc) | IQ 路由、IQ/LQ 容量判断 | DISP_* |
| FPU | [FPUInjector](../src/cpu/o3/FPUInjector.cc) | 浮点运算和 SIMD 指令执行 | FI_* |
| IDU | [CHAOSIDUFI](../src/cpu/o3/CHAOSIDU/CHAOSIDUFI.cc) | 私有译码对象、源寄存器和串行化标志 | CHAOSIDUFI |
| IEX | [iex_fault](../src/cpu/o3/iex_fault.cc) | ARM 整数指令的运算结果 | IEX_* |
| IFU | [ifu_fault](../src/cpu/o3/ifu_fault.cc) | 取指 PC 和取指队列 | IFU_* |
| ISU | [CHAOSIQ](../src/cpu/o3/CHAOSIQ/CHAOSIQ.cc) | 就绪判断、唤醒、选择和功能单元路由 | CHAOSIQ |
| RF_WB | [rfwb](../src/cpu/o3/rfwb.cc) | 标量及向量寄存器读写和写回 | RFWB_* |
| RNU | [rnu_fi](../src/cpu/o3/rnu_fi.cc) | 重命名映射、物理寄存器绑定与释放 | RNU_* |
| ROB | [CHAOSROBFault](../src/cpu/o3/CHAOSROBFault/CHAOSROBFault.cc) | 提交就绪、映射发布和冲刷边界 | CHAOSROBFault |
| lsu | [CHAOSLSQFwd](../src/cpu/o3/CHAOSLSQFwd/CHAOSLSQFwd.cc) | 存储转发、地址路径和队列 | --model 选择 CHAOSLSQFwd、CHAOSAddrPath、CHAOSL1DForward、CHAOSLQ04 或 CHAOSMD04 |
| mmu-final | [MMU](../src/arch/arm/mmu.cc) 与 [MMUPropagation](../src/cpu/o3/MMUPropagation/MMUPropagation.cc) | TLB、页表遍历和翻译结果 | MMUPropagation，--pc 指目标虚拟地址 |

## 合并取舍和证据

- 保留 main 的仓库布局，模拟器采用 lsu 的源码基础。IEX、RNU、Dispatch 共享的改动只接入一次。BPU、Cache、IFU、ISU 从各自补丁提取。其他单元按源码差异接入。各分支的历史结果、镜像和预编译二进制保留在来源提交中。
- main 的旧版 CHAOSCov、CHAOSFUPerm、CHAOSGateFU 和 mem/CHAOSExMon 没有随 lsu 底座带入。当前 ARM 独占监视器位于 arch/arm/CHAOSExMon。旧版 main 的通用脚本可能要求其他组件，检查时请从本目录启动。
- LSU 保留 CHAOSPropagation。MMU 使用独立的 MMUPropagation 和触发计数器，避免相互覆盖。旧 MMU 脚本如直接引用 CHAOSPropagation，需要改为 MMUPropagation。原始分支上的脚本未经本次整体验收。
- 一次选择一个单元。不同型号可能需要特定分支预测器、多 IQ、多核或完整系统，须按原配置搭建。默认示例只用于代表性检查。
- 基线完成、模型命中、故障传播和软件影响分开判断。控制台出现 SE_DONE 只代表示例走到输出点。请对照事件文件、目标序号、修改前后值和提交记录。裸机 M08 通过两个不同的模拟退出码记录实际读值，测试程序在两轮中完全相同。

## 代表性验证结果

2026-12-28，AArch64 openEuler，GCC 12.3.1，SCons 4.5.2，代码提交 `11acb9c8`。同一 ARM gem5.opt 完成 SE 与裸机两次基线、13 组对照和 13 组注入，共 28 次运行。逐份核对原始轨迹，每个单元的对照组命中 0 次，注入组命中 1 次。二进制 SHA-256 为 `db0cdcd670c21f28edd2a1ee14c0db4c1a0d32182fb0d2d88dba68876abb84e0`。

| 模型 | 已核对单元 |
|---|---|
| M001 | Cache、FPU、IDU、IEX、IFU、RF_WB、RNU、ROB |
| M002 | BPU |
| M003 | Dispatch、ISU |
| CHAOSLSQFwd byte_flip | lsu |
| M08 | mmu-final |

MMU 的同一条加载在这套裸机配置中发生两次翻译。首次注入被重试覆盖，第二次翻译才提供实际使用的地址。测试固定选择第 2 次，基线和对照读 17，注入读 34。程序用 m5_exit 0 表示正常值，用 m5_fail 34 标记第二个值。LSU 的旧版转发路径在 countOnly 时提前返回，日志中的候选计数 0 不能用来估计可注入事件总量。本次核对的是注入日志中的实际位翻转。上述检查未验证全部模型、跨单元组合或应用层 SDC。
