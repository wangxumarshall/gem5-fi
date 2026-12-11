# IDU Git 发布报告

## Remote 与分支

| 项 | 值 |
|---|---|
| Remote URL | `https://github.com/wangxumarshall/gem5-fi.git` |
| 基础分支 | `origin/main` |
| 基础 commit | `f104bd830ddb892c20b54047b5e820ebe9430a73` |
| 发布分支 | `IDU`（新建，未合入 main） |
| 分支链接 | `https://github.com/wangxumarshall/gem5-fi/tree/IDU` |
| 代码提交（推送验证） | `b6820a30b038454dd9f212fc70a710746b82188a` |
| 推送方式 | 普通 `git push -u origin IDU`，未使用 force |
| 远程校验 | `git ls-remote --heads origin IDU` 返回同一 SHA |

> **IDU 代码提交固定为 `b6820a30b038454dd9f212fc70a710746b82188a`。**
> 文档提交会使其后的 HEAD 前移；打包时的最终 HEAD 记录在
> `delivery/PACKAGE_MANIFEST.md` 与最终汇报中，远程分支以 `git ls-remote` 为准。

## 提交内容

`git diff --shortstat origin/main...HEAD`（代码提交）：

```
 819 files changed, 83889 insertions(+)
```

包含：

- `CHAOS/gem5/src/cpu/o3/CHAOSIDU/`：新增 SimObject（hh/cc/py/SConscript）。
- `CHAOS/gem5/src/arch/arm/decoder.hh`：新增私有 `decodeChaos`。
- `fetch.cc / decode.cc / rename.cc / commit.cc / rob.cc / cpu.hh`：IDU hooks。
- `CHAOS/gem5/configs/example/arm/idu_m005_fs.py`：M005 ARM FS EL1 配置。
- `idu/`：SE/FS 配置、四个脚本、统一入口、C01–C05 workload 源码与 ELF、
  冻结 Excel、6 份审计/执行/覆盖报告、单元总结、M001–M005 传播报告、
  135 个原始 Trace、75 份关键事件、160 条运行 meta/输出与编译/复现日志。

## 安全与边界

- 未修改 `main`，未修改其他单元分支（只读 fetch 了 `main`/IEX 用于布局参考）。
- 未 force push，未合并到 main。
- 未提交 `CHAOS/gem5/build/`（由嵌套 .gitignore 排除）。
- 未提交任何密钥/Token；`git diff --cached --check` 为 0。
- 实验原始证据与最终文档均未丢失。

## 推送结果

```
 819 files changed, 83889 insertions(+)
[new branch] IDU -> IDU
Branch 'IDU' set up to track remote branch 'IDU' from 'origin'.
```

GitHub 分支：`https://github.com/wangxumarshall/gem5-fi/tree/IDU`
