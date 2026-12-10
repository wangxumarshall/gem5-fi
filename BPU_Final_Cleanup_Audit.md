# BPU 最终代码仓库清理审计报告

**日期**：2026-12-10
**服务器**：0202（aarch64，openEuler 24.03）
**冻结版本**：BPU v5.2.2（2026-12-08 冻结）
**目标仓库**：`https://github.com/wangxumarshall/gem5-fi`（分支 `BPU`）

---

## 1. 清理前的目录结构与总大小

| 顶层目录 | 大小 | 内容 | 处置 |
|---|---:|---|---|
| `source/` | 11 G | gem5-fi-ding 仓库（`CHAOS/gem5/` vendored 源码 125M + `build/` 9.8G + `.git` 634M） | 删除 |
| `deliverables/` | 6.2 G | 证据包 v1–v5.2.2（含 1.15G `v4.zip` 等历史版本） | 删除（v5.2.2 ZIP 已单独保留） |
| `round3/` | 1.4 G | 历史第 3 轮（faults/controls/count 原始 Trace） | 删除 |
| `round4/` | 1.3 G | 历史第 4 轮（C05 定向注入） | 删除 |
| `round2/` | 502 M | 历史第 2 轮 | 删除 |
| `work/` | 33 M | 早期工作（asm/elf/runs/日志） | 删除 |
| `round5/` | 3.5 M | 第 5 轮 M004-C05 修复 | 删除 |
| `round5_2_2/` | 340 K | 最终轮（脚本/报告/验证，已被 v5.2.2 包覆盖） | 删除 |
| `round5_2_1/` | 216 K | 中间轮 | 删除 |
| `round5_2/` | 140 K | 中间轮 | 删除 |
| `inputs/` | 116 K | 最终实验计划 Excel | **保留** |
| `round5_1/` | 100 K | 中间轮 | 删除 |

- **清理前**：总大小 **20 G**，文件 **26,618** 个，目录 **5,128** 个。
- **清理后**：总大小 **2.5 M**，文件 **75** 个，目录 **14** 个。

最大体积文件（清理前）：
- `gem5.opt` 二进制 1.2 GB × 2（`round4/builds/`、`deliverables/.../v4/`）
- `deliverables/BPU_Final_Execution_Evidence_Package_v4.zip` 1.15 GB
- 历史轮 `bpu_trace.jsonl` 原始 Trace 每条约 85 MB（共数百条）

---

## 2. 清理前的主要文件分类

| 分类 | 处置 |
|---|---|
| gem5 vendored 源码 + 编译产物（`build/`、`gem5.opt`） | 用 `patches/BPU_gem5.patch` 重建（已验证逐字节一致） |
| BPU 注入器源码（CHAOSBPUFI + 6 处 hook） | **保留**（patch + `patches/CHAOSBPUFI.*`） |
| workload 汇编（5 个 `.S`，含 C01–C05） | **保留**（`bpu_5x3/src/`） |
| workload ELF（5 个静态二进制） | **保留**（`bpu_5x3/build/`） |
| SE 配置 `bpu_5x3.py` | **保留**（`bpu_5x3/configs/`） |
| 运行/验证/打包脚本 | **保留**（`bpu_5x3/scripts/`，剔除历史打包脚本） |
| 最终矩阵 CSV + `matrix.json` | **保留**（`bpu_5x3/matrix/`） |
| 最终验证 JSON | **保留**（`bpu_5x3/validation/`） |
| 最终实验计划 Excel | **保留**（`inputs/`） |
| 原始 Trace（`.jsonl`/`.jsonl.zst`，约 20M） | 不入代码仓库；保留在权威证据 ZIP |
| 历史轮目录（round2–round5_2_2） | 删除（被 v5.2.2 权威包覆盖） |
| 历史证据包 ZIP（v1–v5_2_1） | 删除（被 v5.2.2 取代） |
| 编译缓存 / `__pycache__` / 日志 / 临时二进制 | 删除 |

---

## 3. 最终保留的文件及其作用

```
README.md                             复现说明（研究目标/版本/模型/复现命令/验证）
BPU_Final_Cleanup_Audit.md            本审计报告
SHA256SUMS.txt                         全部保留文件 SHA256（74 项）
.gitignore                             git 忽略规则（不提交 build/m5out/gem5 重建产物）
patches/
  BPU_gem5.patch                       gem5 重建补丁（CHAOS 框架 + BPU，177 文件，1.68 MB）
  apply_patches.sh                     自动恢复脚本（clone 上游 → apply patch）
  gem5_base_commit.txt                 上游 base commit 62c7bf28
  gem5_branch.txt                      stable
  gem5_impl_commit.txt                 本地 BPU 冻结提交 e1ef753e
  gem5_opt_sha256.txt                  冻结 gem5.opt SHA256
  gem5_remotes.txt                     上游/目标远程
  CHAOSBPUFI.cc/.hh/.py                注入器源码（新增文件，便于审查）
  ras_upstream.cc                      M004 上游 ras.cc 参考
bpu_5x3/
  configs/bpu_5x3.py                   SE 配置
  src/*.S                              5 个 workload（含 C01–C05）
  build/*                              5 个静态 ELF
  scripts/                             运行/验证/打包脚本（19 个）
  matrix/                              最终矩阵（9 个 CSV/JSON）
  validation/                          最终验证（15 个 JSON）
  blocked/BPU_M004_C03_Design_Conflict.md   M004-C03 BLOCKED 审计
  build_manifest.json                  冻结构建清单（gem5.opt/ELF/Excel SHA256）
docs/                                  验收报告/执行摘要/provenance/RAS 分析（6 个）
inputs/gem5-fi-BPU-Final-Paper-Experiment-Plan.xlsx   最终权威实验计划
```

---

## 4. 删除的文件及删除理由

| 删除内容 | 理由 |
|---|---|
| `source/gem5-fi-ding/`（11 G） | gem5 源码由 `BPU_gem5.patch` 重建；`build/` 为编译缓存；`.git`（634M）为 gem5-fi 母项目历史（LSU 等，非 BPU） |
| `deliverables/` 历史版本 ZIP + 解压目录（v1/v2/v3/v4/v4_compact/v5/v5_1/v5_2/v5_2_1） | 被 v5.2.2 权威包取代；v4.zip 达 1.15 GB |
| `round2/`、`round3/`、`round4/`、`round5/`、`round5_1/`、`round5_2/`、`round5_2_1/`、`round5_2_2/` | 历史轮次，最终结果已收敛到 v5.2.2 包 |
| `work/`（33 M） | 早期工作，含 round-3 原始 asm/elf/runs/日志 |
| `__pycache__/`、`*.pyc` | 编译缓存 |

被删除历史证据包 SHA256（追溯用）：

| 包 | SHA256 |
|---|---|
| BPU_Final_Execution_Evidence_Package.zip | `ca1fcd7b6a36c2cd1a6a4c752727664f4b4324be5111f8b3bada45f30ca1e207` |
| ..._v3.zip | `f61e6ccb0c162126a14f30a9ada1eaf36f126e6e5655da8bf860b57b6052e57d` |
| ..._v4.zip | `4b0494e3e51d50787e5a2d804b09f9495155b99f02151087a9489cc249bd2d98` |
| ..._v4_compact.zip | `cff13214f0b35c3edacb90d2a37efe803a30be9ae0dbb48af8331d112143e6b6` |
| ..._v5_compact.zip | `697e312fdff38cf0254edcea3fa0d02d932c820b46e4be2199fb178139d767f1` |
| ..._v5_1_compact.zip | `c6597664e05294e37dc5001d591835551a12d3e3f2e28b5b5db8f0c39de65ddb` |
| ..._v5_2_compact.zip | `d07794300eaa76cc2a06bdd683427cfe6fa623148f9c682cb4dd1d3de8f93147` |
| ..._v5_2_1_compact.zip | `9bf40bacffa186e5439f5cdfe7ab0a72eeace04cd347b72d836c9e02b69536ac` |

**保留**的权威证据包（已移至 `/home/sdc/`，不在代码仓库内）：
- `BPU_Final_Execution_Evidence_Package_v5_2_2_compact.zip`
- SHA256 `5e8b0675dde60fcada416096f31f6c3a935875fd0561b22df4fee06278e1dfe4`

---

## 5. 五种故障模型的保留情况

| 模型 | 语义 | 保留方式 |
|---|---|---|
| M001 | BTB Hit Mask Once | `patches/BPU_gem5.patch`（`maskBTBHit` + SimpleBTB hook）+ `patches/CHAOSBPUFI.cc/.hh` |
| M002 | Conditional Direction Inversion | `patches/BPU_gem5.patch`（`invertCondDir` + cPred hook） |
| M003 | Indirect Target Substitution | `patches/BPU_gem5.patch`（`substIndirectTarget` + SimpleIndirectPredictor hook） |
| M004 | RAS Push Stored-PC Substitution | `patches/BPU_gem5.patch`（`substRasPush` + RAS sidecar observe/rollback/commit） |
| M005 | LocalBP Threshold Update Drop | `patches/BPU_gem5.patch`（`dropLocalUpdate` + LocalBP update/lookup/audit hook） |

注入位置、故障语义、触发条件（ordinal 单次）与持续性（单次，不重写表项/Xn/NZCV/RAS 结构）
均与冻结版一致，未做任何修改。

---

## 6. 五种 Context 与三种 Timing 的保留情况

- **Context C01–C05**：由每个 workload ELF 的 `_start` 解析 `argv[1]`（`C01`…`C05`）分派，
  五个代码块全部保留在 `bpu_5x3/src/*.S` 中（C05 为外层 BTB-miss 投机边界设计）。
- **Timing T01/T02/T03**：`bpu_driver_r4.py` 的 `ceil(0.1/0.5/0.9 × N)` 规则 + ordinal 选择逻辑
  完整保留；count-only 预扫描、ordinal 选择、独立运行、注入控制均保留。
- 冻结 PC 映射（`target_pc`/`good`/`alt`/`ret_pc`/`outer_pc`）保留在 `MODELS`/`CONTEXT_ADDRS`。

---

## 7. M004-C03 BLOCKED 状态

M004-C03 的 3 个 Timing 在 `bpu_5x3/matrix/75_fault_matrix.csv` 中标记
`BLOCKED_DESIGN_CONFLICT`，**未**改成有效样本，**未**通过修改实验设计消除。

根因：Excel Sheet 17 `ContextObjective`（目标 RET 未 pop）与 M004 共用
`FrozenEligiblePredicate`（必须存在唯一配对 RET pop）相互矛盾。审计见
`bpu_5x3/blocked/BPU_M004_C03_Design_Conflict.md`。

---

## 8. gem5 基础版本及源码依赖

- 上游：`https://github.com/gem5/gem5`，分支 `stable`，commit
  `62c7bf284864b83f7308f5e14ca9c80812621c29`（`v25.1.0.1-6-g62c7bf2848`）。
- 已验证：`3e739f0f`（本地 vendoring 提交）的 `CHAOS/gem5` 树与上游 `62c7bf28` 逐字节一致
  （`bpred_unit.cc`/`SConstruct`/`ras.hh` blob SHA 全等）。
- 源码依赖由 `patches/BPU_gem5.patch` 自包含（CHAOS 框架 + BPU 注入器）。

---

## 9. 编译和复现验证结果

### 9.1 gem5 源码重建（patch 逐字节验证）

- `git apply --check patches/BPU_gem5.patch`（在干净 base 检出）→ **OK**。
- 应用后与冻结树 `diff -rq` → **10269 个文件逐字节一致**（退出码 0）。

### 9.2 workload 编译（Smoke Test）

- `gcc -nostdlib -static` 编译 5 个 `.S` → **全部成功**。
- 重建 ELF 与冻结 ELF 的 **BuildID 全部一致**（机器码逐字节相同）：
  - bpu_btb_hit `abc6afb9…`、bpu_direction `9aef4328…`、bpu_indirect `44d44c0a…`、
    bpu_ras_push `c9163c0d…`、bpu_local_update `d972e14f…`。
- 说明：完整文件 SHA256 与冻结 ELF 不同（本机 gcc 10.3.1 与冻结构建宿主 gcc 版本不同，
  导致 section 布局/填充差异），但 BuildID 一致证明**机器码逐字节一致**。

### 9.3 脚本/配置/JSON

- `bpu_5x3.py` 及 8 个运行/验证脚本 `py_compile` → **全部通过**。
- `matrix.json`、`build_manifest.json`、15 个验证 JSON → **全部合法 JSON**。

### 9.4 最终矩阵一致性

- `matrix.json`：75 fault（72 `PREDICTION_RECOVERED` + 3 `BLOCKED_DESIGN_CONFLICT`）、
  25 control（全 `CONTROL_OK`）、25 count-only。
- `fetch_consumption_validation_all72.json`：`valid_count=72`、`complete_chain=72`、
  `trace_incomplete=0` —— 与最终验收统计一致。

> 按冻结约束，**未重跑任何 Fault/Control/Count-only、未重编译 gem5、未修改 C++ 注入源码**。

---

## 10. 最终目录结构

见 `README.md` 第 14 节；完整文件清单见 `SHA256SUMS.txt`（74 项）。

---

## 11. Git Commit 与 GitHub 远程分支

- 本地 BPU 冻结提交（gem5-fi-ding 仓库）：`e1ef753e9fe61e1f8575ea4260c8637108b35dc3`
- 上游 base：`62c7bf284864b83f7308f5e14ca9c80812621c29`
- GitHub BPU 分支提交链（父 → 子）：
  1. `f104bd8`（= main，`Merge pull request #63`）
  2. `ddbc0f2`（BPU 最小仓库内容提交）
  3. `5e8f47a`（审计 provenance 最终化）
  4. `75b5b02`（补录冻结 workload ELF 二进制）
- GitHub BPU 分支最终 HEAD：**`75b5b02bf2f6fa01c03cf3c0ad093e6b23e6cb58`**（此后仅本审计文件的最终化提交；最终 HEAD 精确值另见交付压缩包 `BPU_Git_Info.txt`）
- GitHub 远程分支：`https://github.com/wangxumarshall/gem5-fi/tree/BPU`

---

## 12. SHA256 校验信息

- 全部保留文件：`SHA256SUMS.txt`（74 项）。
- 关键文件：
  - `patches/BPU_gem5.patch`：见 `SHA256SUMS.txt`
  - 权威证据包 `BPU_Final_Execution_Evidence_Package_v5_2_2_compact.zip`：
    `5e8b0675dde60fcada416096f31f6c3a935875fd0561b22df4fee06278e1dfe4`
  - 冻结构建 gem5.opt：`776358ac8a50332c15408539787c7554512500ab689dfca9324ccdfbdb283f66`
  - 最终 Excel：`976fd12960b45d22eb4dc848b0e94f011db87b0dafcadbfc2c89b702e2636467`

---

## 13. 关键执行命令及实际执行结果

| 命令 | 结果 |
|---|---|
| `git diff --relative=CHAOS/gem5 3e739f0f e1ef753e` | 生成 `BPU_gem5.patch`（177 文件，1.68 MB） |
| `git apply --check BPU_gem5.patch`（干净 base） | OK |
| `diff -rq`（重建树 vs 冻结树） | 10269 文件一致，退出码 0 |
| `gcc -nostdlib -static` 5 个 `.S` | 全部成功，BuildID 全一致 |
| `python3 -m py_compile`（config + 8 脚本） | 全部通过 |
| JSON 合法性校验（17 个） | 全部合法 |
| `unzip -t`（v5.2.2 证据包） | OK |
| `sha256sum`（v5.2.2 证据包） | `5e8b0675…` 匹配冻结记录 |
| `rm -rf`（source/deliverables/round2–5/work） | 20 G → 2.5 M |

（Git 推送命令 `git push origin BPU`；内容提交 `ddbc0f2`，父提交 `f104bd8` = main。）
