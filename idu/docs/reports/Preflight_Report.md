# P1 资格预检报告（Golden / Count-only）

每个 (Model, Context) 独立运行 fault-off golden 与 count-only；M005 使用 ARM FS EL1。合格事件定义：

- M001/M002/M003/M005：动态合格事件必须在目标 DynInst **实际退休**（`eligible_retired`）后才计入 N。
- M004：冻结合格事件为 **Decode→Rename 发布事件且发布时 ROB 中确有在途旧 DynInst**（`older_rob_entries>0`），按发布序计数。
- `ordinal = ceil(pct × N)`，T01/T02/T03 必须互异。

| Model | Ctx | Golden Oracle | Count-only Oracle | N(decode) | N(qualified) | Ordinals (decode ordinal) | Status |
|---|---|---|---|---|---|---|---|
| M001 | C01 | 0x9B | 0x9B | 6 | 5 | T01=2, T02=4, T03=6 | PASS |
| M001 | C02 | 0x50028 | 0x50028 | 5 | 5 | T01=1, T02=3, T03=5 | PASS |
| M001 | C03 | 0x9B | 0x9B | 5 | 5 | T01=1, T02=3, T03=5 | PASS |
| M001 | C04 | 0x9B | 0x9B | 5 | 5 | T01=1, T02=3, T03=5 | PASS |
| M001 | C05 | 0x9B | 0x9B | 5 | 5 | T01=1, T02=3, T03=5 | PASS |
| M002 | C01 | 0x69 | 0x69 | 6 | 5 | T01=2, T02=4, T03=6 | PASS |
| M002 | C02 | 0xCD | 0xCD | 5 | 5 | T01=1, T02=3, T03=5 | PASS |
| M002 | C03 | 0x69 | 0x69 | 5 | 5 | T01=1, T02=3, T03=5 | PASS |
| M002 | C04 | 0x13B | 0x13B | 5 | 5 | T01=1, T02=3, T03=5 | PASS |
| M002 | C05 | 0x13B | 0x13B | 5 | 5 | T01=1, T02=3, T03=5 | PASS |
| M003 | C01 | 0x50 | 0x50 | 6 | 5 | T01=2, T02=4, T03=6 | PASS |
| M003 | C02 | 0xA0 | 0xA0 | 5 | 5 | T01=1, T02=3, T03=5 | PASS |
| M003 | C03 | 0x0 | 0x0 | 5 | 5 | T01=1, T02=3, T03=5 | PASS |
| M003 | C04 | 0x285 | 0x285 | 5 | 5 | T01=1, T02=3, T03=5 | PASS |
| M003 | C05 | 0xFFFFFFFFFFFFFF60 | 0xFFFFFFFFFFFFFF60 | 5 | 5 | T01=1, T02=3, T03=5 | PASS |
| M004 | C01 | 0xB9 | 0xB9 | 4 | 4 | T01=1, T02=2, T03=4 | PASS |
| M004 | C02 | 0xE6 | 0xE6 | 18 | 18 | T01=2, T02=9, T03=17 | PASS |
| M004 | C03 | 0x1D6 | 0x1D6 | 4 | 4 | T01=1, T02=2, T03=4 | PASS |
| M004 | C04 | 0x145 | 0x145 | 5 | 5 | T01=1, T02=3, T03=5 | PASS |
| M004 | C05 | 0x271 | 0x271 | 4 | 4 | T01=1, T02=2, T03=4 | PASS |
| M005 | C01 | handler=0,cont=3,esr=0,elr=0 | handler=0,cont=3,end=True | 3 | 3 | T01=1, T02=2, T03=3 | PASS |
| M005 | C02 | handler=0,cont=3,esr=0,elr=0 | handler=0,cont=3,end=True | 3 | 3 | T01=1, T02=2, T03=3 | PASS |
| M005 | C03 | handler=0,cont=3,esr=0,elr=0 | handler=0,cont=3,end=True | 3 | 3 | T01=1, T02=2, T03=3 | PASS |
| M005 | C04 | handler=0,cont=3,esr=0,elr=0 | handler=0,cont=3,end=True | 3 | 3 | T01=1, T02=2, T03=3 | PASS |
| M005 | C05 | handler=0,cont=3,esr=0,elr=0 | handler=0,cont=3,end=True | 3 | 3 | T01=1, T02=2, T03=3 | PASS |

## M005 ARM FS 预检（EL1 精确异常与恢复）

| Ctx | handler_count | continuation_count | ESR_EL1 | ELR_EL1 | SPSR_EL1 | 结束标记 |
|---|---|---|---|---|---|---|
| C01 | 0 | 3 | 0x0 | 0x0 | 0x0 | True |
| C02 | 0 | 3 | 0x0 | 0x0 | 0x0 | True |
| C03 | 0 | 3 | 0x0 | 0x0 | 0x0 | True |
| C04 | 0 | 3 | 0x0 | 0x0 | 0x0 | True |
| C05 | 0 | 3 | 0x0 | 0x0 | 0x0 | True |

无故障时 handler_count=0、continuation_count=3，目标 NOP 正常执行；FS 配置为 EL1h、VBAR_EL1=0x80001000、DAIF 屏蔽（同步异常不受影响）。

## Pilot 摘要

| Model | Fault Oracle | Control Oracle | 关键证据 |
|---|---|---|---|
| M001 | 0x91 | 0x9B | consumer_rename:130, consumer_retire:103, eligible_qualified:5, eligible_retired:5, inject:1, inst_built:1, overwrite_waw:59, rename_target:1, retire:1 |
| M002 | 0x7B | 0x69 | consumer_rename:136, consumer_retire:104, eligible_qualified:5, eligible_retired:5, inject:1, inst_built:1, overwrite_waw:61, rename_rat:1, retire:1 |
| M003 | 0x58 | 0x50 | consumer_rename:124, consumer_retire:103, eligible_qualified:5, eligible_retired:5, fault_macro_structure:1, inject:1, normal_macro_structure:6, overwrite_waw:56, rename_target:2, retire:1, target_uop_retire:1, uop_build:2 |
| M004 | 0xB9 | 0xB9 | decode_publish:5, eligible_qualified:3, eligible_retired:3, inject:1, rename_serialize_enter:1, rename_serialize_exit:1, rename_target:1, retire:1 |
| M005 | handler=1,cont=3 | handler=0,cont=3 | commit_fault:1, eligible_qualified:3, eligible_retired:2, inject:1, inst_built:1, rename_target:1, squash:1, trap_taken:1 |
