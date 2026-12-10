# BPU 历史溯源与数据来源 (Provenance, v5.2.2)

v5.2.2 是最后一次交付修正与正式冻结。**无源码修改（ras.cc 未改）、无重跑、无重编译**
：权威原始数据（72 Fault / 24 Control / 24 Count-only / M004-C03 blocked）与 v5.2 /
v5.2.1 完全一致；v5.2.2 仅补齐 RAS divergence 逐事件输出、规范分类、更新复现报告、
整理历史审计文件。

## 1. 有效 Fault（72）来源

- 第五轮 M004-C05（3）：`BPU-M004-C05-T{01,02,03}-F-R5`（round5/faults，gem5 `776358ac…`）。
- 第四轮 C05（12，M001/M002/M003/M005）：`BPU-M00X-C05-T{01,02,03}-F`（round4/faults）。
- 第三轮非 C05（57）：`BPU-{M}-{C}-T{01,02,03}-F`（round3/faults）。

## 2. Control（24）/ Count-only（24）来源

第五轮 M004-C05（-R5）+ 第四轮 C05（M001/2/3/5）+ 第三轮非 C05（19）。

## 3. M004-C03（BLOCKED）

`BLOCKED_DESIGN_CONFLICT`（C03 callee 无条件跳走、无配对 RET pop），证据见
`03_raw_data/blocked/`（Fault/Control/Count-only 三个样本）。不将 BLOCKED 算作有效实验。

## 4. 历史交付包（服务器原始路径，未复制进 v5.2.2）

| 名称 | SHA256 |
|---|---|
| v1 | `ca1fcd7b6a36c2cd1a6a4c752727664f4b4324be5111f8b3bada45f30ca1e207` |
| v2 | `3b78826b3eff36f3514555f8c362f7c70edc3121f8290e08eef6c5596c5e5a75` |
| v3 | `f61e6ccb0c162126a14f30a9ada1eaf36f126e6e5655da8bf860b57b6052e57d` |
| v4 | `4b0494e3e51d50787e5a2d804b09f9495155b99f02151087a9489cc249bd2d98` |
| v4_compact | `cff13214f0b35c3edacb90d2a37efe803a30be9ae0dbb48af8331d112143e6b6` |
| v5_compact | `697e312fdff38cf0254edcea3fa0d02d932c820b46e4be2199fb178139d767f1` |
| v5_1_compact | `c6597664e05294e37dc5001d591835551a12d3e3f2e28b5b5db8f0c39de65ddb` |
| v5_2_compact | `d07794300eaa76cc2a06bdd683427cfe6fa623148f9c682cb4dd1d3de8f93147` |
| v5_2_1_compact | `9bf40bacffa186e5439f5cdfe7ab0a72eeace04cd347b72d836c9e02b69536ac` |

注：v4_compact 内部报告曾误记 `aee921cb…`，实际文件为 `cff13214…`（已修正）。

## 5. gem5 二进制 SHA256 链

第三轮 `545c88cb…` → 第四轮 `0e4484a2…` → 第五轮 `776358ac…`（observation-only；
v5.1/v5.2/v5.2.1/v5.2.2 沿用第五轮二进制，无源码修改）。

## 6. 冻结计数

```text
experiment_rerun_count = 0
gem5_rebuild_count = 0
source_cpp_modification_count = 0
```