# IDU 单元总结（5×5×3）

| 项目 | 数值 |
|---|---|
| 故障模型 | 5 |
| Context | 5 |
| Timing | 3 |
| Fault | 75 |
| Control | 25 |
| 平台 | M001–M004 SE；M005 ARM FS EL1 |

## 终态

| Terminal | Count |
|---|---|
| SDC | 36 |
| ACTIVATED_MASKED | 9 |
| SERIALIZATION_DELAY_ONLY | 11 |
| SQUASHED | 4 |
| DETECTED_CONTAINED | 15 |

合计 75 个 Fault，无 Crash/Hang，无 BLOCKED/TRACE_INCOMPLETE；60/60 个 SE Oracle 与冻结预期一致；M005 15/15 精确异常并恢复。

## 证据与复现
- 原始 Trace：`idu/evidence/traces/`（135 个 JSONL）
- 运行输出：`idu/evidence/run_outputs/`（stdout/stderr/meta/terminal）
- 复现入口：`idu/scripts/run_all_idu_experiments.sh`
- 版本限制：base commit 身份 UNOBSERVED（squash 导入），见 Source_Audit.md。
