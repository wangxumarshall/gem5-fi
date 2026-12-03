# ROB Final Code Cleanup Report

- 服务器：0202 · 工作目录：`/home/sdc/gem5-fi-ROB`
- 日期：2026-12-03
- 目标：只保留一个最小、完整、干净、可独立复现 ROB 正式故障注入实验的代码仓库，并在
  GitHub 形成唯一权威 `ROB` 分支。

## 1. 整理前目录结构（顶层）

| 路径 | 大小 | 分类 | 处置 |
|---|---|---|---|
| `gem5/`（含 `build/` 9.7G） | 9.8G | 源码 + 构建产物 | 保留源码，删除 `build/` |
| `deliverables/` | 178M | 历史交付 ZIP/报告 | 删除 |
| `ROB_FINAL/` | 119M | 历史 Round1–3 结果 | 删除 |
| `ROB_Final_Evidence_Closure/` | 55M | 最终证据（解压版） | 删除（v2 ZIP 已归档） |
| `evidence/` | 41M | Round1 原始证据 | 删除 |
| `ROB_M004_M005/` | 23M | Round4 补充实验 | 删除 |
| `ROB_M003/` | 12M | M003 审计 | 删除 |
| `reports/`、`audit/`、`configs/` | ~48K | 历史报告/空目录 | 删除 |
| 多个历史 ZIP/SHA256 | ≈50M | 交付包 | 删除（保留 v2 收口包） |

## 2. 整理后目录结构

```text
gem5-fi-ROB/
├── README.md
├── .gitignore
├── gem5/                  # gem5 25.1.0.1 完整源码闭包（无 build/）
├── inputs/                # 权威 Excel 方案 + 解包文本
├── workloads/rob/         # M001–M005 的 .S 源码 + ELF（可重建）+ symbols
├── scripts/               # 驱动 / 生成 / 验证脚本 + 构建入口
├── docs/                  # 本清理/复现/GitHub 报告
├── validation/            # 复现运行输出与参考索引（不提交 Git）
└── ROB_Final_Evidence_Closure_Package_v2.zip  # 最终证据归档（不提交 Git）
```

## 3. 权威源码版本选择依据

五个模型经历多轮修正，最终共同所需的全部功能（均含在 `ROB` 分支单提交 `6943124`）：

- M001：`Commit::markCompletedInsts` 完成标记有界延迟 + Head Stall 观测
  （`observeCommitHead`/`observeM001Commit`，第三轮）。
- M002：`Commit::commitHead` committed-map 替换 + 物理寄存器生命周期观测
  （`observeM002Rename`/`observeM002CommitPublish`，第五轮）。
- M003：`Commit::commitHead` SoftwareBreakpoint 抑制 + EL1h FS 工作负载 + Guest Oracle
  （第三轮）。
- M004：恢复 PC/NPC 替换 + Fetch 消费观测（`observeFetchConsume` 记 pc+npc，第四轮）。
- M005：`childPc` 资格门控 + cutoff 扩展 + Producer WB / Consumer Rename 观测（第五轮）。

已确认最终 M005 五个 Context 均 N=3、T01/T02/T03 ordinal=1/2/3、Child 均为 MOV X20,X21，
未误用 M005 修复前版本。

## 4. 删除文件清单（分类）

### DELETE_REDUNDANT

- `gem5/build/`（9.7G，可重新编译）。
- `deliverables/`、`ROB_FINAL/`、`evidence/`、`ROB_M004_M005/`、`ROB_M003/`、
  `ROB_Final_Evidence_Closure/`（历史/解压证据，已由 v2 收口包 + git bundle 归档）。
- 历史 ZIP/SHA256（`ROB_Final_Evidence_Closure_Package[.sha256]`(v1)、
  `ROB_M003_Complete_Evidence_Audit_Package*`、`ROB_M004_M005_Supplementary_Experiments_Final*`、
  `ROB_Final_Evidence_Closure_SHA256*.txt`）。
- `reports/`、`audit/`、`configs/`（历史报告/空目录）。
- `workloads/rob/m003_fs.S`（第二轮 EL3 遗留，被 EL1h 版本取代）、
  `scripts/stats.py`、`scripts/stats_v2.py`（早期统计，被 `validate.py`/`build_final_results.py` 取代）。

### KEEP_REQUIRED

`gem5/`（源码闭包）、`workloads/rob/*.S + symbols*.tsv`、`inputs/`（Excel + 解包）、
`scripts/`（driver/gen/validate/构建入口）、`README.md`、`.gitignore`。

### KEEP_REFERENCE

`ROB_Final_Evidence_Closure_Package_v2.zip`（最终证据，存于仓库顶层，不提交 Git）；
`/home/sdc/ROB_archive/rob_corrective_history.bundle`（完整 Git 历史归档）。

### REVIEW_REQUIRED → 结论：无依赖，已确认可删

对 MMU/LSU/IEX/FPU/RF_WB/Cache 等其他单元的代码/数据未做任何删除；服务器上
`/home/sdc/gem5-fi-mmu*`、`/home/sdc/gem5-fi-fpu*`、`/home/sdc/gem5-fi-ding`、
`/home/sdc/wangxu/gem5-fi` 等均属其他单元/他人工作副本，未触碰。

## 5. 删除前后磁盘占用

| | 占用 |
|---|---|
| 整理前 | 11G |
| 整理后 | 264M（含 .git 123M + 最终证据 zip 7.6M） |

## 6. 历史证据归档位置

- 完整 Git 历史（含所有轮次提交）：`/home/sdc/ROB_archive/rob_corrective_history.bundle`
  （96M，`git bundle verify` 通过）。
- 最终证据收口包：`/home/sdc/ROB_archive/ROB_Final_Evidence_Closure_Package_v2.zip` +
  `.sha256`（与磁盘副本 SHA256 一致）。

## 7. 对其他单元影响检查

未删除任何非 ROB 路径；git 远程 `wangxumarshall/gem5-fi` 上已存在的 FPU、IEX、RF_WB、
lsu、mmu-final、main 及各类 feat/* 分支均未改动。本地仅保留一个 ROB 权威分支（推送后）。