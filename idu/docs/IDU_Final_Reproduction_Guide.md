# IDU 最终复现指南（从零开始）

## 1. 获取代码

```bash
git clone https://github.com/wangxumarshall/gem5-fi.git gem5-fi-IDU
cd gem5-fi-IDU
git switch IDU
```

只使用 IDU 单元时不需要初始化 `gem5-fs` / `sdcshield` 子模块；IDU 的 gem5 源码位于
`CHAOS/gem5`，`idu/gem5` 是指向它的相对符号链接。

## 2. 环境依赖

- Linux aarch64，96 核建议 `-j64`；内存 ≥ 32 GiB。
- GCC 10.3.1（gem5 25.1 树可编译；官方支持 11–14，10 有告警但可构建）。
- Python 3.11（gem5 内嵌；`gem5.components` 需要 ≥3.10）。
- `aarch64-linux-gnu-gcc`（仅重新生成 workload 时需要；ELF 已随仓库提供）。
- 无 protobuf/capstone/PNG/HDF5 也能构建（会关闭相应可选功能）。

## 3. 编译 gem5

```bash
cd CHAOS/gem5
PYTHON_CONFIG=/opt/python3.11/bin/python3.11-config \
  PATH=/opt/python3.11/bin:$PATH \
  scons build/ARM/gem5.opt -j64
```

产物：`CHAOS/gem5/build/ARM/gem5.opt`（`idu/gem5/build/ARM/gem5.opt` 通过符号链接可见）。

## 4. 运行实验

在 `idu/` 下执行统一入口：

```bash
cd idu
./scripts/run_all_idu_experiments.sh
```

阶段顺序：golden + count-only 预扫描 → 每模型 Pilot → 75 Fault + 25 Control →
报告生成。输出目录：`golden/`、`preflight/`、`pilots/`、`experiments/`、`reports/`。

### 单模型 / 单 Context / 单 Timing

```bash
./scripts/run_all_idu_experiments.sh --models M003
./scripts/run_all_idu_experiments.sh --models M001 --contexts C03
python3 scripts/run_idu_matrix.py formal --models M005 --contexts C01 --timings T02
```

### SE 与 FS 区别

- M001–M004：ARM SE，配置 `configs/se/idu_5x3.py`，ELF 由 argv 选择 C01–C05。
- M005：ARM FullSystem / EL1，配置 `CHAOS/gem5/configs/example/arm/idu_m005_fs.py`，
  每个 Context 一个 ELF；EL3→EL1h、VBAR_EL1=0x80001000、同步 vector 0x200、
  handler 记录 ESR/ELR 后 ELR+4/ERET，UART EOT 结束。**不能用 SE 替代。**

## 5. 结果验证

- `reports/formal_index.json`：75 条 Fault 记录，含 ordinal、EventID、Oracle、
  配对 Control、终态与证据。
- `reports/Experiment_Inventory.csv`：160 条运行（25 golden、25 count-only、
  10 pilot、100 formal）。
- `reports/Experiment_Execution_Report.md`：终态统计与逐 (M,C,T) 表。
- `evidence/traces/`：135 个原始 JSONL Trace。
- 基准终态：SDC 36、Masked 9、Delay-only 11、Squashed 4、Detected-contained 15。

### 判定标准

- 每个 Fault 恰好一个 `inject`。
- M001–M003：Oracle 与 Control 不同 + 消费者因果边 → SDC；WAW 覆盖且未读取 →
  Masked；提交前 squash → SQUASHED。
- M004：stall 进入时 `older_rob_entries>0`，退出后同 seq 退休，数据与 Control 相同 →
  SERIALIZATION_DELAY_ONLY；提交前 squash → SQUASHED。
- M005：`handler_count=1`、`continuation_count=3`、ESR_EL1=0x02000000（EC=0, IL=1）、
  ELR=目标 PC、ERET 续行 → DETECTED_CONTAINED。

## 6. 已知限制

- 目标 base commit `226778cf…` 的 git 身份为 UNOBSERVED（源码 squash 导入），
  已用行级锚点审计替代，见 `docs/reports/Source_Audit.md`。
- `defaultCache` 逐对象查询、执行单元读操作数瞬间值、M003 uop imm 字段、
  M005 ERET 指令本身未直接插桩；均有替代证据并在 Trace Coverage 中说明。
