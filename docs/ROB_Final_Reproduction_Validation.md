# ROB Final Reproduction Validation

- 服务器：0202 · 工作目录：`/home/sdc/gem5-fi-ROB`
- 日期：2026-12-03 · Git Commit：`0d8e93b`（源码 `6943124`）
- 复现环境：删除 `gem5/build/` 后的**干净编译** + 删除历史目录后的**干净源码树**，
  未使用历史二进制、未依赖未提交工作副本。

## 1. 编译验证

```bash
cd gem5
PYTHON_CONFIG=/opt/python3.11/bin/python3.11-config scons build/ARM/gem5.opt -j $(nproc)
```

- 结果：成功，`gem5/build/ARM/gem5.opt`（1,247,614,504 字节）。
- gem5 版本 25.1.0.1，Python 3.11（SE 配置 PEP 604 兼容），ARM + RUBY/CHI。
- 工作负载：`python3 scripts/gen_workloads.py`（20/20）+ `python3 scripts/gen_m003_fs.py`（5/5）成功重建。

## 2. 动态时机验证（无故障预扫描）

每个 Model-Context 由 `--count_only` 预扫描得到 N，按 T01=ceil(0.10N)、T02=ceil(0.50N)、
T03=ceil(0.90N) 计算 ordinal（三 ordinal 不重复）。逐样本 manifest 见
`validation/ROB_Final_Eligible_Event_Manifest.csv`。

- M001/M002/M004：C01–C05 均 N=5（M001/M002）、N=4（M004，C05 N=3）。
- M003：C01–C05 均 N=3。
- **M005：五个 Context 均 N=3，T01/T02/T03 ordinal=1/2/3，15 个 Child 均为
  MOV X20,X21（PC 0x400158，child_op=orr）**，Child 执行/就绪/未提前 squash 均满足
  冻结资格，未复现旧版 T02 的 Child 身份错误。

## 3. 完整实验验证（25 Control + 75 Fault）

| 模型 | Fault | SDC | ACTIVATED_MASKED | 与权威一致 |
|---|---:|---:|---:|---|
| M001 | 15 | 0 | 15 | ✅ |
| M002 | 15 | 4 | 11 | ✅ |
| M003 | 15 | 15 | 0 | ✅ |
| M004 | 15 | 4 | 11 | ✅ |
| M005 | 15 | 4 | 11 | ✅ |
| **总计** | **75** | **27** | **48** | ✅ |

- 0 Crash / 0 Hang / 0 Simulator Error / 0 INCONCLUSIVE / 0 BLOCKED。
- 每样本恰好一次注入（`CHAOS_CLIP_INJECTED=1`），Fault/Control 同 workload/ELF/配置/ROI。
- `scripts/validate.py --outroot validation/runs --expected-check` → **VALIDATION PASSED**。

## 4. 关键传播证据复现验证

- **M001**：`inject_m001` → `m001_pending_head_snapshot`（7–8 次）→ `m001_head_reached` →
  `m001_head_stall_begin` → `m001_head_stall_end` → `release_m001` → `m001_target_commit`。
- **M002**：`m002_rename_dest`（Pnew 分配）+ `m002_commit_publish`（published=Palt, freed=旧 X0）
  + `arch_read_x0_m002`（消费者读 Palt）+ `inject_m002`。
- **M003**：`inject_m003`（SoftwareBreakpoint 清除）+ commit trace BRK 提交行 + handler eret +
  Guest Oracle（current_el=1, esr/elr/spsr, signature 33→23）。
- **M004**：`inject_m004`（pred/actual/alt 的 pc+npc）+ `fetch_consume_m004`（consumed pc+npc）。
- **M005**：`inject_m005`（cutoff before/after）+ `m005_producer_wb` + `m005_consumer_rename`
  （WB-before-Rename + 同 phys）+ `squash_cutoff_m005_{rob,rename,iew}` +
  `m005_{iq,lsq}_squash_*` + child commit。

证据完整性逐样本见 `validation/ROB_Final_Evidence_Completeness.csv`（**75/75 COMPLETE**）。

## 5. 与权威实验比较

与 `ROB_Final_Evidence_Closure_Package_v2.zip`（权威收口）统计完全一致：27 SDC + 48
ACTIVATED_MASKED。未修改 Oracle/故障语义以人为获得该统计。

## 6. 未解决问题

无。干净编译、工作负载重建、100 样本完整复现、关键传播证据均通过。
