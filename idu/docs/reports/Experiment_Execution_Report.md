# P3 正式实验执行报告

- 正式 Fault 运行：**75** / 75 目标
- 配对 Control 运行：**25** / 25（每个 Model×Context 一次）
- 每组 Fault 在注入前均有独立 fault-off golden 与 count-only 预检；Fault/Control 共用同一 ELF、布局、配置、ROI、目标 PC 与 oracle。

## 终态统计

| Terminal | Count |
|---|---|
| SDC | 36 |
| DETECTED_CONTAINED | 15 |
| SERIALIZATION_DELAY_ONLY | 11 |
| ACTIVATED_MASKED | 9 |
| SQUASHED | 4 |

## 按模型 × 上下文

| Model | Ctx | N | T01 (ord : terminal / result) | T02 | T03 | Control result |
|---|---|---|---|---|---|---|
| M001 | C01 | 5 | 2 : SDC / 0x91 | 4 : SDC / 0x91 | 6 : SDC / 0x91 | 0x9B |
| M001 | C02 | 5 | 1 : SDC / 0x50026 | 3 : SDC / 0x50026 | 5 : SDC / 0x50026 | 0x50028 |
| M001 | C03 | 5 | 1 : ACTIVATED_MASKED / 0x9B | 3 : ACTIVATED_MASKED / 0x9B | 5 : ACTIVATED_MASKED / 0x9B | 0x9B |
| M001 | C04 | 5 | 1 : SDC / 0x91 | 3 : SDC / 0x91 | 5 : SDC / 0x91 | 0x9B |
| M001 | C05 | 5 | 1 : SDC / 0x91 | 3 : SDC / 0x91 | 5 : SDC / 0x91 | 0x9B |
| M002 | C01 | 5 | 2 : SDC / 0x7B | 4 : SDC / 0x7B | 6 : SDC / 0x7B | 0x69 |
| M002 | C02 | 5 | 1 : SDC / 0xF0 | 3 : SDC / 0xF0 | 5 : SDC / 0xF0 | 0xCD |
| M002 | C03 | 5 | 1 : ACTIVATED_MASKED / 0x69 | 3 : ACTIVATED_MASKED / 0x69 | 5 : ACTIVATED_MASKED / 0x69 | 0x69 |
| M002 | C04 | 5 | 1 : SDC / 0x11A | 3 : SDC / 0x11A | 5 : SDC / 0x11A | 0x13B |
| M002 | C05 | 5 | 1 : SDC / 0x14B | 3 : SDC / 0x14B | 5 : SDC / 0x14B | 0x13B |
| M003 | C01 | 5 | 2 : SDC / 0x58 | 4 : SDC / 0x58 | 6 : SDC / 0x58 | 0x50 |
| M003 | C02 | 5 | 1 : SDC / 0xA8 | 3 : SDC / 0xA8 | 5 : SDC / 0xA8 | 0xA0 |
| M003 | C03 | 5 | 1 : ACTIVATED_MASKED / 0x0 | 3 : ACTIVATED_MASKED / 0x0 | 5 : ACTIVATED_MASKED / 0x0 | 0x0 |
| M003 | C04 | 5 | 1 : SDC / 0x295 | 3 : SDC / 0x295 | 5 : SDC / 0x295 | 0x285 |
| M003 | C05 | 5 | 1 : SDC / 0xFFFFFFFFFFFFFF68 | 3 : SDC / 0xFFFFFFFFFFFFFF68 | 5 : SDC / 0xFFFFFFFFFFFFFF68 | 0xFFFFFFFFFFFFFF60 |
| M004 | C01 | 4 | 1 : SERIALIZATION_DELAY_ONLY / 0xB9 | 2 : SERIALIZATION_DELAY_ONLY / 0xB9 | 4 : SERIALIZATION_DELAY_ONLY / 0xB9 | 0xB9 |
| M004 | C02 | 18 | 2 : SQUASHED / 0xE6 | 9 : SQUASHED / 0xE6 | 17 : SERIALIZATION_DELAY_ONLY / 0xE6 | 0xE6 |
| M004 | C03 | 4 | 1 : SERIALIZATION_DELAY_ONLY / 0x1D6 | 2 : SERIALIZATION_DELAY_ONLY / 0x1D6 | 4 : SERIALIZATION_DELAY_ONLY / 0x1D6 | 0x1D6 |
| M004 | C04 | 5 | 1 : SQUASHED / 0x145 | 3 : SQUASHED / 0x145 | 5 : SERIALIZATION_DELAY_ONLY / 0x145 | 0x145 |
| M004 | C05 | 4 | 1 : SERIALIZATION_DELAY_ONLY / 0x271 | 2 : SERIALIZATION_DELAY_ONLY / 0x271 | 4 : SERIALIZATION_DELAY_ONLY / 0x271 | 0x271 |
| M005 | C01 | 3 | 1 : DETECTED_CONTAINED / h=1 | 2 : DETECTED_CONTAINED / h=1 | 3 : DETECTED_CONTAINED / h=1 | h=0 |
| M005 | C02 | 3 | 1 : DETECTED_CONTAINED / h=1 | 2 : DETECTED_CONTAINED / h=1 | 3 : DETECTED_CONTAINED / h=1 | h=0 |
| M005 | C03 | 3 | 1 : DETECTED_CONTAINED / h=1 | 2 : DETECTED_CONTAINED / h=1 | 3 : DETECTED_CONTAINED / h=1 | h=0 |
| M005 | C04 | 3 | 1 : DETECTED_CONTAINED / h=1 | 2 : DETECTED_CONTAINED / h=1 | 3 : DETECTED_CONTAINED / h=1 | h=0 |
| M005 | C05 | 3 | 1 : DETECTED_CONTAINED / h=1 | 2 : DETECTED_CONTAINED / h=1 | 3 : DETECTED_CONTAINED / h=1 | h=0 |

## Oracle 对照

- M001–M004：60/60 的 Fault 软件结果与冻结预期一致。
- 预期不一致：0
- M005：15/15 均满足 handler_count=1、continuation_count=3、目标 ELR、ESR_EL1=0x02000000（EC=0, IL=1, ISS=0）。

## M004 串行化延迟证据

| Ctx | Timing | ord | Terminal | older_rob@stall | stall ticks |
|---|---|---|---|---|---|
| C01 | T01 | 1 | SERIALIZATION_DELAY_ONLY | 18 | 69000 |
| C01 | T02 | 2 | SERIALIZATION_DELAY_ONLY | 56 | 68000 |
| C01 | T03 | 4 | SERIALIZATION_DELAY_ONLY | 132 | 68000 |
| C02 | T01 | 2 | SQUASHED | 67 | None |
| C02 | T02 | 9 | SQUASHED | 31 | None |
| C02 | T03 | 17 | SERIALIZATION_DELAY_ONLY | 86 | 70000 |
| C03 | T01 | 1 | SERIALIZATION_DELAY_ONLY | 9 | 69500 |
| C03 | T02 | 2 | SERIALIZATION_DELAY_ONLY | 24 | 69000 |
| C03 | T03 | 4 | SERIALIZATION_DELAY_ONLY | 54 | 69000 |
| C04 | T01 | 1 | SQUASHED | 8 | None |
| C04 | T02 | 3 | SQUASHED | 58 | None |
| C04 | T03 | 5 | SERIALIZATION_DELAY_ONLY | 70 | 63000 |
| C05 | T01 | 1 | SERIALIZATION_DELAY_ONLY | 35 | 69500 |
| C05 | T02 | 2 | SERIALIZATION_DELAY_ONLY | 75 | 68000 |
| C05 | T03 | 4 | SERIALIZATION_DELAY_ONLY | 155 | 68000 |

说明：4 个 SQUASHED 样本注入命中了随后被 squash 的推测 DynInst；按 Excel 终态定义归为 SQUASHED（错误未进入架构状态），不计为注入失败，也不计入 SERIALIZATION_DELAY_ONLY。

## M005 ARM FS 精确异常

| Ctx | Timing | handler | cont | ESR_EL1 | ELR_EL1 | SPSR_EL1 | vector PC |
|---|---|---|---|---|---|---|---|
| C01 | T01 | 1 | 3 | 0x2000000 | 0x800017E0 | 0x5 | 0x80001200 |
| C01 | T02 | 1 | 3 | 0x2000000 | 0x800017E0 | 0x5 | 0x80001200 |
| C01 | T03 | 1 | 3 | 0x2000000 | 0x800017E0 | 0x5 | 0x80001200 |
| C02 | T01 | 1 | 3 | 0x2000000 | 0x800017F4 | 0x5 | 0x80001200 |
| C02 | T02 | 1 | 3 | 0x2000000 | 0x800017F4 | 0x5 | 0x80001200 |
| C02 | T03 | 1 | 3 | 0x2000000 | 0x800017F4 | 0x5 | 0x80001200 |
| C03 | T01 | 1 | 3 | 0x2000000 | 0x800017F0 | 0x5 | 0x80001200 |
| C03 | T02 | 1 | 3 | 0x2000000 | 0x800017F0 | 0x5 | 0x80001200 |
| C03 | T03 | 1 | 3 | 0x2000000 | 0x800017F0 | 0x5 | 0x80001200 |
| C04 | T01 | 1 | 3 | 0x2000000 | 0x800017F4 | 0x5 | 0x80001200 |
| C04 | T02 | 1 | 3 | 0x2000000 | 0x800017F4 | 0x5 | 0x80001200 |
| C04 | T03 | 1 | 3 | 0x2000000 | 0x800017F4 | 0x5 | 0x80001200 |
| C05 | T01 | 1 | 3 | 0x2000000 | 0x800017EC | 0x60000005 | 0x80001200 |
| C05 | T02 | 1 | 3 | 0x2000000 | 0x800017EC | 0x60000005 | 0x80001200 |
| C05 | T03 | 1 | 3 | 0x2000000 | 0x800017EC | 0x60000005 | 0x80001200 |

## 未完成 / 阻塞 / 未观测

- BLOCKED：0（25 个 Model×Context 预检全部 PASS，正式运行 75/75 均注入一次）。
- TRACE_INCOMPLETE：0。
- SIMULATOR_ERROR / HANG：0。
- SQUASHED：4（M004 C02 T01/T02、C04 T01/T02），均有 squash 事件且无退休，属于冻结终态之一。
- UNOBSERVED：`defaultCache` 成员的直接查询未实现；以“私有构造 + 后续同字实例仍正常译码”作为无缓存污染的证据（见 Trace_Coverage_Report）。
