# gem5-fi BPU 单元 — 最小可复现仓库（v5.2.2 冻结版）

这是 **gem5-fi** 项目中 **BPU（分支预测器）故障注入单元**的独立、最小、可复现代码仓库，
对应 GitHub 仓库 `wangxumarshall/gem5-fi` 的 **`BPU`** 分支。

BPU 实验已于 **2026-12-08 冻结为 v5.2.2**：此后不再重跑实验、不再重编译 gem5、不再修改
故障注入源码。本仓库只包含**复现最终实验设计**所需的代码、配置与脚本，不含任何中间结果、
历史版本、原始 Trace 或编译产物。

---

## 1. 研究目标

定量回答：**分支预测器（BPU）的哪个子结构、以什么故障形态、在什么动态时机注入单比特/单次
故障，会产生可观测的 SDC（静默数据损坏）或能被架构状态自恢复（PREDICTION_RECOVERED）**。

本单元在 AArch64 O3 乱序、耦合前端（`decoupledFrontEnd=false`）平台上，对五种预测器子结构
实施**定向单次（single-shot）注入**，并建立了**严格 Fetch 因果链验证器**，证明每次注入都
真实地经过「错误预测 → 错误路径 Fetch → resolve 重定向 → squash → 正确路径提交」的完整链路。

---

## 2. gem5 基础版本与 Commit

| 项目 | 值 |
|---|---|
| 上游仓库 | `https://github.com/gem5/gem5` |
| 分支 | `stable` |
| Base Commit | `62c7bf284864b83f7308f5e14ca9c80812621c29` |
| `git describe` | `v25.1.0.1-6-g62c7bf2848`（tag `v25.1.0.1` 之后 6 个 commit） |

本仓库**不 vendored gem5 源码**（约 125 MB），而是提供：
- `patches/gem5_base_commit.txt` — 上游 base commit；
- `patches/BPU_gem5.patch` — 在 base commit 之上叠加 **CHAOS 框架 + BPU 注入器** 的自包含补丁
  （177 个文件，已验证可逐字节重建冻结源码树，共 10269 个文件）；
- `patches/apply_patches.sh` — 自动恢复脚本（clone 上游 → checkout base → apply patch）。

> 验证记录：patch 由本地 gem5-fi-ding 仓库的 BPU 冻结提交（`e1ef753e`）经
> `git diff --relative=CHAOS/gem5 <base> <bpu-final>` 生成，并在干净 base 检出中
> `git apply --check` + 应用后 `diff -rq` 逐字节比对通过。

---

## 3. CHAOS 相关源码修改

BPU 注入器为 `CHAOSBPUFI`（`src/cpu/o3/CHAOSBPU/CHAOSBPUFI.{cc,hh,py}`），是 **SimObject**
定向注入器，**取代** 遗留的 `CHAOSBPU` 概率/窗口注入器（该遗留注入器针对本 campaign 保持禁用）。

修改/新增的文件（相对 gem5 树根 `src/` / `configs/`）：

| 文件 | 变更 |
|---|---|
| `src/cpu/o3/CHAOSBPU/CHAOSBPUFI.cc/.hh/.py` | **新增**：5×3 定向注入器（M001–M005） |
| `src/cpu/o3/CHAOSBPU/SConscript` | 增加 `CHAOSBPUFI` SimObject 编译 |
| `src/cpu/o3/fetch.cc` | 增加 `observeFetchRequest/observeFetchInst/observeFetchSquash` 真实 Fetch 观测 |
| `src/cpu/pred/bpred_unit.cc` | 增加 `observeSquash/observeCommit/observePredict/observeLookupContext/observeCommitUpdate` 钩子 |
| `src/cpu/pred/2bit_local.cc` | 增加 M005 `LocalBP` 更新/探测/审计钩子 |
| `src/cpu/pred/simple_indirect.cc` | 增加 M003 间接目标替换钩子 |
| `src/cpu/pred/ras.hh` | 增加 M004 RAS push/pop/rollback/commit 观测钩子 |
| `configs/se/bpu_5x3.py` | **新增**：SE 配置（AArch64 O3 + 分支预测器装配 + 注入参数） |

> 上面 `src/...` 路径对应 gem5 树根；在 gem5-fi 母仓库中位于 `CHAOS/gem5/src/...`。

---

## 4. 五种故障模型的实现位置（冻结 hook 点）

每个模型有一个**冻结注入点**，只改动目标输出副本，从不重写表项 / Xn / NZCV / RAS 结构：

| 模型 | 语义 | Hook 方法 | 调用位置 |
|---|---|---|---|
| **M001** BTB Hit Mask Once | 屏蔽一次有效 BTB 命中 | `maskBTBHit()` | `SimpleBTB::lookup` 返回真实目标后、`provider=BTB` 被消费前 |
| **M002** Conditional Direction Inversion | 条件分支方向取反一次 | `invertCondDir()` | `cPred->lookup` 返回原始方向后、方向分派/历史更新前 |
| **M003** Indirect Target Substitution | 间接跳转目标替换 | `substIndirectTarget()` | `SimpleIndirectPredictor` 命中后、`way->target` 拷贝到输出前（只改输出副本） |
| **M004** RAS Push Stored-PC Substitution | RAS push 的返回地址替换 | `substRasPush()` + `observeRasPush/Pop/Rollback/Commit` | `buildRetPC` 产生正常返回地址后、`ras->push` 消费前（观测式 sidecar 记录 LIFO 栈） |
| **M005** LocalBP Threshold Update Drop | 丢弃一次 LocalBP 计数器更新写 | `dropLocalUpdate()` + `observeCommitUpdate/observeLocalLookup/observeLocalUpdateAudit` | `LocalBP::update` 索引解析后、计数器写前 |

完整注入器契约见 `patches/BPU_gem5.patch` 中的 `CHAOSBPUFI.hh` 头注释。

---

## 5. 五种 Context 的配置方式

五种 Context 由**运行时 argv** 选择（不是独立 .S 文件）：每个 workload ELF 内部用
`_start` 解析 `argv[1]`（`"C01"`…`"C05"`）后跳转到对应代码块：

| Context | 语义 |
|---|---|
| **C01** Baseline Activation | 预热的直接无条件分支，基线激活 |
| **C02** Activation Variation | 目标跨 64B cache line 对齐的激活变化 |
| **C03** Limited Dependency | 单指令错误路径窗口（短依赖） |
| **C04** Extended Dependency | 12 条指令长错误路径窗口（扩展依赖） |
| **C05** Control & Speculation | 外层 BTB-miss 分支重定向（真实投机边界，见下） |

C05 采用「多个不同静态 PC 的外层无条件 `b`/`bl` 分支」设计：每个外层分支首次执行 BTB-miss
→ 方向预测 fall-through（诱饵）→ decode 识别无条件分支并 redirect 到共享目标块，从而在每次
目标事件前**真实发生一次外层错预测**。GHR 敏感模型（M002/M003）用 `bl`/`ret` 返回保持 GHR
稳定；目标块置于外层分支之前（低地址）避免错误路径 cascade 消费 single-shot ordinal。

每个 workload 的冻结静态 PC 映射（`target_pc`/`good`/`alt`/`ret_pc`/`outer_pc`）见
`bpu_5x3/scripts/bpu_driver_r4.py` 的 `MODELS` / `CONTEXT_ADDRS` 常量。

---

## 6. T01 / T02 / T03 动态时机选择规则

三个动态时机基于 **count-only 预扫描**得到的合格事件数 `N` 计算：

```
T01 = ceil(0.10 * N)     # 第 10% 个合格事件（早期）
T02 = ceil(0.50 * N)     # 第 50% 个合格事件（中期）
T03 = ceil(0.90 * N)     # 第 90% 个合格事件（后期）
```

注入器用**合格事件 ordinal 计数**（`targetOrdinal`）单次命中：在第 `targetOrdinal` 个合格事件
处施加 mutation（`mutationEnabled=true`），计数/其他事件只观测不改变状态。`N < 3` 时三个时机
无法区分，标记 `BLOCKED_NO_ELIGIBLE_EVENT`。

---

## 7. 编译环境与依赖

- **宿主**：原生 aarch64（openEuler 24.03），无交叉工具链。
- **gem5 依赖**：`scons`、Python 3（标准 gem5 v25 工具链）。冻结构建使用 py311：
  `PYTHON_CONFIG=/home/sdc/py311/bin/python3.11-config /home/sdc/py311/bin/scons`。
- **workload 依赖**：宿主 `gcc`（workload ELF 用 `gcc -nostdlib -static` 编译）。
- **验证脚本依赖**：Python 3 + `zstd`（解压 `.jsonl.zst` 原始 Trace，仅用于离线审计）。

---

## 8. 编译命令

### 8.1 恢复 gem5 源码并编译

```bash
# 1) 恢复 gem5 源码（clone 上游 base + 应用 BPU 补丁）
./patches/apply_patches.sh            # 默认 clone 到 ./gem5

# 2) 编译 gem5.opt（干净构建必须 -j16，避免 29GB 宿主 OOM）
cd gem5 && scons -j16 build/ARM/gem5.opt

# 3) 校验二进制身份
sha256sum build/ARM/gem5.opt
# 期望（冻结记录）：776358ac8a50332c15408539787c7554512500ab689dfca9324ccdfbdb283f66
```

### 8.2 编译 workload ELF

```bash
bpu_5x3/scripts/build_workloads.sh     # 5 个 .S → bpu_5x3/build/（无扩展名 ELF）
```

（`.S` 已包含 C01–C05 全部代码块；`generate_c05.py` 为 C05 块生成的**历史来源脚本**，
保留作 provenance，正常情况下无需重跑。）

---

## 9. 单个实验的运行命令

```bash
# count-only（预扫描，得到 N）
gem5.opt --outdir=/tmp/run \
  bpu_5x3/configs/bpu_5x3.py \
  --cmd=bpu_5x3/build/bpu_btb_hit \
  --args=C01 --predictor=TournamentBP --model=M001 --context=C01 --timing=COUNT \
  --target-ordinal=0 --target-pc=0x400188 --good-target=0x400198 \
  --trace-file=/tmp/bpu_trace.jsonl

# fault（单次注入，--mutation；ordinal = T01/T02/T03 计算值）
gem5.opt --outdir=/tmp/run \
  bpu_5x3/configs/bpu_5x3.py \
  --cmd=bpu_5x3/build/bpu_btb_hit --args=C01 \
  --predictor=TournamentBP --model=M001 --context=C01 --timing=T01 \
  --target-ordinal=<T01> --target-pc=0x400188 --good-target=0x400198 \
  --mutation --trace-file=/tmp/bpu_trace.jsonl
```

`--cmd` 路径、`--target-pc` / `--good-target` / `--alt-target` / `--ret-pc` / `--outer-branch-pc`
等冻结参数见 `bpu_5x3/scripts/bpu_driver_r4.py` 的 `MODELS` 与 `CONTEXT_ADDRS`。

---

## 10. 全部实验矩阵的运行命令

矩阵 = 5 模型 × 5 Context × 3 Timing = **75 条 Fault**，以及每 (模型,Context) 各一条
**Control**（`--mutation` 关闭）与一条 **Count-only**（预扫描）。

冻结时代码用 Driver 自动跑批（`bpu_driver_r4.py` 内含路径常量，指向 0202 冻结期目录）：

```bash
# 完整矩阵（在冻结期 round4 目录下）
python3 bpu_driver_r4.py pipeline BPU-M001 C01   # 单 (模型, Context)：count → ctrl → T01/T02/T03
python3 run_all_r4.py                             # 全部 5×5 组合
```

> Driver 内含 `/home/sdc/gem5-fi-BPU/source/gem5-fi-ding`（`REPO`）、
> `/home/sdc/gem5-fi-BPU/round4/...`（`ELF_DIR`/`RUNS_DIR`）等**冻结期绝对路径**。在其他宿主复现时，
> 请先将 `bpu_driver_r4.py` 顶部 5 个路径常量改为本机布局（`REPO`/`GEM5`/`CONFIG`/`ELF_DIR`/`RUNS_DIR`），
> 或直接按第 9 节的单条命令逐条执行（最底层命令与 Driver 一致）。

---

## 11. 结果验证方法

### 11.1 单条结果分类（Fault / Control / Count-only）

每条 run 的 stdout 以 `RESULT=0xb{m}0{c}` 输出签名（oracle），Driver 按如下规则终局分类：

- **Control**（`--mutation` 关闭）：`RESULT` 匹配期望 oracle → `CONTROL_OK`，否则 `CONTROL_MISMATCH`。
- **Count-only**：统计 `eligible` 事件数 `N`，供 T01/T02/T03 计算。
- **Fault**（`--mutation` 开启）：结合 oracle 比对 + `firstdiff`（预测首次分叉）+ 完整
  fetch 因果链判定：
  - oracle 不匹配 + `firstdiff` → **SDC**；oracle 不匹配、无 `firstdiff` → `ARCH_STATE_CORRUPTION`；
  - oracle 匹配 + `firstdiff` + 完整因果链 + resolve + commit → **PREDICTION_RECOVERED**；
  - 其他组合 → `ACTIVATED_MASKED` / `INJECTION_NOT_ACTIVATED` / `TRACE_INCOMPLETE`。

严格因果链（`_validate_fetch_chain`）：
`eligible(applied) → predict(seq=S) → wrong-path fetch(seq>S, tick<resolve.tick) →
resolve_squash(pred_target≠actual_pc) → fetch_squash(redirect=actual_pc) → commit_retire(seq=S)`。

### 11.2 离线审计（不重跑实验，用冻结原始数据）

冻结原始 Trace（`.jsonl.zst`）不在本代码仓库，而在权威证据包
`BPU_Final_Execution_Evidence_Package_v5_2_2_compact.zip`（SHA256 见第 15 节）。可在其
`03_raw_data/` 上离线重算：

```bash
python3 bpu_5x3/scripts/rebuild_m004_ras_audit.py  --raw-data-dir <...>/03_raw_data/faults --out-dir /tmp/a1
python3 bpu_5x3/scripts/validate_ras_divergence.py   --raw-data-dir <...>/03_raw_data/faults --out-dir /tmp/a2
python3 bpu_5x3/scripts/validate_fetch_consumption.py --raw-data-dir <...>/03_raw_data/faults --out-dir /tmp/a3
```

已验证：以上脚本仅依赖最终包内 `03_raw_data/faults/`、不依赖服务器绝对路径、不需要
PYTHONPATH、不重编译 gem5、不运行注入，支持任意 CWD 执行。

---

## 12. 如何识别 M004-C03 的 BLOCKED 状态

M004-C03（RAS push stored-PC 替换 × Limited Dependency）在最终矩阵中标记为
**`BLOCKED_DESIGN_CONFLICT`**，不是有效样本，也**不得**通过修改实验设计消除。

根因（见 `bpu_5x3/blocked/BPU_M004_C03_Design_Conflict.md`）：Excel Sheet 17 的
`ContextObjective` 要求「目标 RET 不发生 pop（entry 被 rollback/discard）」，而 M004 全
Context 共用的 `FrozenEligiblePredicate` 要求「目标 push entry 与唯一配对 RET pop 关联」。
二者**无法同时成立**（不可能既 pop 又不 pop），属设计内部冲突，本轮冻结为 BLOCKED，待研究者
裁决后再决定是否纳入正式矩阵。

- 其 3 个 Timing（T01/T02/T03）在 75 Fault 矩阵中标记 `BLOCKED_DESIGN_CONFLICT`，**不计入**有效样本；
- 其 count-only 与 Control 仍保留（作为历史/补充诊断证据），但**不作为正式合格样本**。

识别：`bpu_5x3/matrix/75_fault_matrix.csv` 中 `BPU-M004-C03-T0*` 三行 `terminal` 列为
`BLOCKED_DESIGN_CONFLICT`。

---

## 13. 最终实验结果的预期统计（冻结）

| 项目 | 最终结果 |
|---|---:|
| 故障模型 | 5 |
| 计划 Fault 条件 | 75 |
| 有效 Fault | 72（全部 `PREDICTION_RECOVERED`） |
| Control | 24（另有 M004-C03 补充诊断 1 条） |
| Count-only | 24（另有 M004-C03 补充诊断 1 条） |
| BLOCKED | 3（M004-C03 × T01/T02/T03） |
| 完整 Fetch 因果链 | 72/72 |
| TRACE_INCOMPLETE | 0 |

统计来源：`bpu_5x3/matrix/matrix.json`（75 fault / 25 control / 25 count）与
`bpu_5x3/validation/fetch_consumption_validation_all72.json`
（`valid_count=72, complete_chain=72, trace_incomplete=0`）。

> 说明：`matrix.json` 记录 25 control / 25 count（含 M004-C03 的补充诊断），正式合格为
> 24 / 24（排除 M004-C03），与设计冲突审计结论一致。

---

## 14. 目录结构

```
.
├── README.md                          # 本文件
├── BPU_Final_Cleanup_Audit.md         # 清理审计报告
├── SHA256SUMS.txt                     # 关键文件 SHA256
├── patches/
│   ├── BPU_gem5.patch                 # gem5 重建补丁（CHAOS + BPU，177 文件）
│   ├── apply_patches.sh               # 自动恢复脚本
│   └── gem5_*.txt                     # base commit / branch / impl commit / opt sha256 / remotes
├── bpu_5x3/
│   ├── configs/bpu_5x3.py             # SE 配置
│   ├── src/*.S                        # 5 个 workload（含 C01–C05）
│   ├── build/*                        # 5 个静态 ELF
│   ├── scripts/                       # 运行 / 验证 / 打包脚本
│   ├── matrix/                        # 最终矩阵 CSV + matrix.json
│   ├── validation/                    # 最终验证 JSON
│   ├── blocked/BPU_M004_C03_Design_Conflict.md
│   └── build_manifest.json            # 冻结构建清单
├── docs/                              # 验收报告 / 执行摘要 / provenance / RAS 分析
└── inputs/                            # 最终权威实验计划 Excel
```

---

## 15. 权威证据包与校验

实验的**完整执行证据**（原始 Trace `.jsonl.zst`、逐事件 RAS 审计等）保存在独立权威 ZIP，
不在本代码仓库内：

- **BPU_Final_Execution_Evidence_Package_v5_2_2_compact.zip**
- SHA256：`5e8b0675dde60fcada416096f31f6c3a935875fd0561b22df4fee06278e1dfe4`

本仓库关键文件 SHA256 见 `SHA256SUMS.txt`。