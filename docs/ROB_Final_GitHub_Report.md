# ROB Final GitHub Report

- 日期：2026-12-03

## 1. 仓库信息

| 项 | 值 |
|---|---|
| GitHub 仓库 | `https://github.com/wangxumarshall/gem5-fi` |
| 最终分支 | `ROB`（大写） |
| 分支访问地址 | `https://github.com/wangxumarshall/gem5-fi/tree/ROB` |

## 2. Commit

| 项 | 值 |
|---|---|
| 本地 HEAD | `9a189e07288a88cd17b429c6ee398b2eab96dd2f` |
| 远程 ROB | `9a189e07288a88cd17b429c6ee398b2eab96dd2f`（一致） |

提交历史（3 个，孤儿分支，干净历史）：

- `6943124` Finalize ROB fault injection framework with reproducible 5x5x3 experiments
- `0d8e93b` Reproducibility: configurable outroot for M003 FS driver + wrapper scripts + cleanup report
- `9a189e0` Reproduction validation: 27 SDC + 48 masked confirmed + reports + manifests

## 3. Push 命令与输出

```bash
git remote add origin git@github.com:wangxumarshall/gem5-fi.git
git push -u origin ROB
```

输出（节选）：

```
To github.com:wangxumarshall/gem5-fi.git
 * [new branch]      ROB -> ROB
Branch 'ROB' set up to track remote branch 'ROB' from 'origin'.
```

`git ls-remote --heads origin ROB` → `9a189e07288a88cd17b429c6ee398b2eab96dd2f  refs/heads/ROB`。

## 4. 远程分支检查

- 推送前远程 **无** `ROB` 分支（`git ls-remote --heads origin ROB` 为空）→ 推送为**新分支**，
  未覆盖任何既有工作。
- 远程已存在的其他单元分支（FPU、IEX、RF_WB、lsu、mmu-final、main、docs/o3-atlas、
  各类 feat/* 等）**未改动**。

## 5. 最终工作区 git status

```
## ROB...origin/ROB   （clean，无未提交改动）
```

## 6. 删除的旧 ROB 分支

| 分支 | 原指向 | 处置 | 原因 |
|---|---|---|---|
| `ROB-corrective` | `3ce6c22` | 删除（本地） | 被 ROB 最终分支完整替代；历史已归档于 `/home/sdc/ROB_archive/rob_corrective_history.bundle` |
| `ROB`（旧） | `9b15547` | 删除后重建 | 第二轮旧版，被孤儿分支替代 |

## 7. 保留的分支及原因

- `ROB`：唯一权威 ROB 实验分支。
- 远程其他单元分支（FPU/IEX/RF_WB/lsu/mmu-final/main/feat/*）：属其他微架构单元或
  独立用途，未触碰。
- 本地 tag `v1-original`（round-1 历史锚点，保留，未推送）。
