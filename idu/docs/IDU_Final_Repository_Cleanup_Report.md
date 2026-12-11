# IDU 最终仓库清理与收尾报告

日期：2026-12-11

## 1. 原始目录审计

| 项 | 值 |
|---|---|
| 绝对路径 | `/home/sdc/gem5-fi-IDU` |
| 分支 / HEAD | `master` / `8207c7c6ca1282097e892a0e15e09950d6ce2855` |
| 工作区 | 不干净：7 个已修改源码 + 未跟踪的实验结果/配置/脚本/旧交付包 |
| 远程 | 未配置（本任务新增 `origin=https://github.com/wangxumarshall/gem5-fi.git`） |
| 文件数 | 17,479 |
| 大小 | 10,596,631,272 字节（约 9.9 GiB） |
| 符号链接 / 子模块 | 无本地符号链接；无已初始化子模块 |
| 主要占用 | `gem5/build/` 9.7 GiB（5,312 个文件，含 1.24 GB `gem5.opt`） |

### 文件分类（清理前）

| 类别 | 路径 | 处置 |
|---|---|---|
| FINAL_REQUIRED | `gem5/src/cpu/o3/CHAOSIDU/`、7 个 O3 修改文件、`configs/`、`scripts/`、`workloads/`、`inputs/` | 移植到 IDU 分支 |
| FINAL_EVIDENCE | `golden/`、`preflight/`、`pilots/`、`experiments/`、`traces/`、`evidence/` | 精选后放入 `idu/evidence/` |
| FINAL_DOCUMENT | `reports/*.md`、`delivery/*` | 精选后放入 `idu/docs/`，旧交付包由新包替代 |
| INTERMEDIATE | `build_idu*.log`、`src/` 源码快照副本 | 删除；最终编译日志保留在 `idu/evidence/build_logs/` |
| TEMPORARY | `m5out/`、`gem5/build/`、`__pycache__` | 删除 |
| OBSOLETE | 旧版 `delivery/IDU_Propagation_Evidence_Package.zip`、旧顶层结果目录 | 删除，由 `idu/` 最终证据替代 |
| UNKNOWN | 无 | — |

## 2. 备份

清理前完整备份（含源码、构建产物、实验输出、Git 元数据）：

`/home/sdc/IDU_cleanup_backup_20261211`（10 GiB，17,479 个文件）

## 3. 清理内容

| 删除项 | 文件数 | 原因 |
|---|---:|---|
| `gem5/build/` | 5,312 | 编译缓存/对象文件，可由源码重建；二进制 SHA256 已记录 |
| 旧顶层 `golden/ preflight/ pilots/ experiments/ traces/ evidence/ reports/ src/ configs/ scripts/ workloads/ delivery/` | 1,733 | 中间/重复证据；精选后进入 `idu/evidence`、`idu/docs` |
| `build_idu*.log` | 14 | 中间编译日志；最终成功日志保留 |
| `m5out/` | 1 | 临时输出 |
| 旧 `README.md` | 1 | 被 `idu/README.md` 与仓库主 README 取代 |

未删除备份目录之外任何内容；未使用 `git clean -fdx`；未修改其他微架构单元。
旧工作区改动在切换分支前以 git stash 保存（`IDU final working state before IDU branch`），并另有完整备份。

## 4. 最终目录结构

```
/home/sdc/gem5-fi-IDU/                 # branch IDU, based on origin/main f104bd83
├── CHAOS/gem5/                        # vendored gem5 source
│   ├── src/cpu/o3/CHAOSIDU/           # injector + tracer (new)
│   ├── src/arch/arm/decoder.hh        # private decodeChaos
│   ├── src/cpu/o3/{fetch,decode,rename,commit,rob}.cc, cpu.hh
│   └── configs/example/arm/idu_m005_fs.py
├── idu/
│   ├── gem5 -> ../CHAOS/gem5
│   ├── configs/{se,fs}
│   ├── scripts/{run_idu_matrix.py,run_all_idu_experiments.sh,generate_reports.py,generate_final_docs.py}
│   ├── workloads/{src,build}
│   ├── inputs/                        # frozen Excel
│   ├── docs/                          # final reports + audit/coverage
│   └── evidence/                      # 135 traces, key events, summaries, curated outputs, build/run logs
└── (main-owned: CHAOS其他单元、docs、tools、tests 等，未修改)
```

| 指标 | 清理前 | 清理后 |
|---|---:|---:|
| 文件数（不含 `.git`/`delivery`） | 12,167 | 12,088（含 main 的 gem5 源文件） |
| 大小（不含 `.git` 与 `delivery`） | — | 228,745,377 字节（约 218 MiB） |
| 全目录大小（含 `.git`/`delivery`） | 9.9 GiB | 318 MiB（build 已删除） |

说明：最终保留的是 `origin/main` 的完整 gem5 源码树（包含其他单元代码，按要求不删除），
IDU 仅新增/修改自身文件；因此文件数不是“越小越好”，而是“无重复、无缓存、无废弃”。

## 5. 版本信息

- 目标基础 gem5 commit（冻结方案记录）：`226778cf7d71e5cd47c8153fe7ef4eeabf82b858`
- 原实验快照 commit：`8207c7c6ca1282097e892a0e15e09950d6ce2855`
- IDU 分支基础：`origin/main f104bd830ddb892c20b54047b5e820ebe9430a73`
- 限制：原快照为 squash 导入，基础 commit 身份 **UNOBSERVED**；已用源码行级锚点复核，
  见 `docs/reports/Source_Audit.md`。未伪造 commit 历史。

## 6. 编译验证

```bash
cd CHAOS/gem5
PYTHON_CONFIG=/opt/python3.11/bin/python3.11-config \
  PATH=/opt/python3.11/bin:$PATH scons build/ARM/gem5.opt -j64
```

- 结果：成功，0 error（首次失败于缺失 `decodeChaos`，补齐并移到 public 后成功）。
- 二进制：`CHAOS/gem5/build/ARM/gem5.opt`
- SHA256：`c6600c0e189198a9d806ca1a01d6e5446ecee8cb992d5ba3fcb6c99511857fc0`
- 大小：1,238,582,432 字节
- 日志：`idu/evidence/build_logs/build_idu_branch_final.log`
- 环境：aarch64 / GCC 10.3.1 / Python 3.11.9 / gem5 25.1 树。

## 7. 完整复现验证

实际重跑：

- 25 组 golden + 25 组 count-only（全覆盖）
- 5 个模型 Pilot（Fault + Control）
- 75 个 Fault + 25 个 Control
- 共 100 个正式条件，全部完成

结果核对（逐 (Model, Context, Timing) 对比历史基准）：**75/75 的 ordinal、
Terminal、Fault Oracle、Control Oracle 完全一致（0 mismatch）**。

| 模型 | SDC | Masked | Delay-only | Squashed | Detected-contained |
|---|---:|---:|---:|---:|---:|
| M001 | 12 | 3 | 0 | 0 | 0 |
| M002 | 12 | 3 | 0 | 0 | 0 |
| M003 | 12 | 3 | 0 | 0 | 0 |
| M004 | 0 | 0 | 11 | 4 | 0 |
| M005 | 0 | 0 | 0 | 0 | 15 |
| 合计 | 36 | 9 | 11 | 4 | 15 |

- 75/75 注入恰好一次。
- 60/60 SE Oracle 与冻结预期一致。
- M005 全部在 ARM FS EL1 下完成精确异常 + ESR/ELR + ERET 恢复。
- 无 Crash、Hang、BLOCKED、TRACE_INCOMPLETE。

## 8. 未完成项与限制

1. base commit git 身份无法独立复核（UNOBSERVED），已保留该限制。
2. `defaultCache` 逐对象查询、执行单元操作数瞬间值、M003 uop imm 字段、
   M005 ERET 指令本身未直接插桩；已在 `Trace_Coverage_Report.md` 标注并用替代证据。
3. M004 的 4 个 SQUASHED 样本为注入命中随后被 squash 的推测实例，
   是冻结终态之一，不计为 Delay-only 或注入失败。

## 9. Git

- Remote：`https://github.com/wangxumarshall/gem5-fi.git`
- 基础分支：`origin/main`（`f104bd83…`）
- 目标分支：`IDU`（未合入 main，未触碰其他分支）
- 代码 commit：`b6820a30b038454dd9f212fc70a710746b82188a`（推送已验证）。
- 推送结果与最终 HEAD：见 `IDU_Git_Publish_Report.md`。
