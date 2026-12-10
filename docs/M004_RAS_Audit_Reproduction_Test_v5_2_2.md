# M004 RAS 审计复现测试 (v5.2.2)

本报告记录从 v5.2.1 上游权威包重扫描 12 组 M004 Trace、并独立重建审计结果的
**实际命令与输出**（非计划命令）。

## 1. 输入版本

- 上游权威包：`BPU_Final_Execution_Evidence_Package_v5_2_1_compact.zip`
- 上游 ZIP 服务器绝对路径：
  `/home/sdc/gem5-fi-BPU/deliverables/BPU_Final_Execution_Evidence_Package_v5_2_1_compact.zip`
- 上游 ZIP 实际 SHA256：
  `9bf40bacffa186e5439f5cdfe7ab0a72eeace04cd347b72d836c9e02b69536ac`
- 本轮工作目录：`/home/sdc/gem5-fi-BPU/round5_2_2/`
- 最终 ZIP 版本：`BPU_Final_Execution_Evidence_Package_v5_2_2_compact.zip`

## 2. 实际复现过程与输出

```bash
unzip -t /home/sdc/gem5-fi-BPU/deliverables/BPU_Final_Execution_Evidence_Package_v5_2_1_compact.zip
# No errors detected in compressed data

zstd -d -q -c 03_raw_data/faults/BPU-M004-C05-T01-F-R5/bpu_trace.jsonl.zst | head -1
# {"type":"fetch_squash", ...}
```

### 2.1 M004 身份审计

```bash
python3 04_source/scripts/rebuild_m004_ras_audit.py \
  --raw-data-dir 03_raw_data/faults --out-dir /tmp/bpu_final_audit
```

输出：`M004 samples=12 FULL_PAIRED=12`；C05-T01 关键值
`inj_line=46 spec_seq=38 final_ret_seq=42 actual=0x400228`（spec pop→restore→re-pop
证据完整）。

### 2.2 RAS divergence 逐事件审计

```bash
python3 04_source/scripts/validate_ras_divergence.py \
  --raw-data-dir 03_raw_data/faults --out-dir /tmp/bpu_final_divergence
```

输出（真实）：

```
BPU-M004-C01-T01-F: EMPTY_RAS_RETURN_NO_TARGET div_ev=0 empty_pop=2
BPU-M004-C01-T02-F: EMPTY_RAS_RETURN_NO_TARGET div_ev=0 empty_pop=2
BPU-M004-C01-T03-F: EMPTY_RAS_RETURN_NO_TARGET div_ev=0 empty_pop=2
BPU-M004-C02-T01-F: NONE div_ev=0 empty_pop=0
BPU-M004-C02-T02-F: NONE div_ev=0 empty_pop=0
BPU-M004-C02-T03-F: NONE div_ev=0 empty_pop=0
BPU-M004-C04-T01-F: NONE div_ev=0 empty_pop=0
BPU-M004-C04-T02-F: NONE div_ev=0 empty_pop=0
BPU-M004-C04-T03-F: NONE div_ev=0 empty_pop=0
BPU-M004-C05-T01-F-R5: EMPTY_RAS_RETURN_NO_TARGET div_ev=43 empty_pop=1
BPU-M004-C05-T02-F-R5: EMPTY_RAS_RETURN_NO_TARGET div_ev=44 empty_pop=2
BPU-M004-C05-T03-F-R5: EMPTY_RAS_RETURN_NO_TARGET div_ev=44 empty_pop=2
TOTAL divergence events = 131
TOTAL empty-pop events   = 11
```

### 2.3 72 Fault Fetch 审计

```bash
python3 04_source/scripts/validate_fetch_consumption.py \
  --raw-data-dir 03_raw_data/faults --out-dir /tmp/bpu_final_fetch
```

输出：`valid faults=72 COMPLETE_CHAIN=72 TRACE_INCOMPLETE=0`。

### 2.4 JSON/CSV 一致性

从解压目录重跑后，`M004_RAS_All12_Identity_Audit_v5_2_1.{json,csv}` 与
`fetch_consumption_validation_all72.{json,csv}` 与包内权威文件 `diff` 结果为无差异。

## 3. M004 结果

- 12/12 `FULL_PAIRED`。
- 12 组原始 Trace（C01/C02/C04/C05 × T01/T02/T03）。
- JSON 独立重建结果与 `05_validation/M004_RAS_All12_Identity_Audit_v5_2_1.json` 一致。
- CSV 独立重建结果与 `02_matrix/M004_RAS_All12_Identity_Audit_v5_2_1.csv` 一致。
- C05-T01 speculative pop/restore/re-pop 证据完整（spec_seq=38 → restore → final seq=42）；
  C05-T02/T03 无 speculative pop（按实际 Trace）。

## 4. Divergence 结果

| 样本 | div 事件 | empty-pop |
|---|---:|---:|
| C01 ×3 | 0 | 2 ×3 |
| C02 ×3 | 0 | 0 |
| C04 ×3 | 0 | 0 |
| C05-T01 | 43 | 1 |
| C05-T02 | 44 | 2 |
| C05-T03 | 44 | 2 |

- 全部逐事件记录数量：131 条（JSON + CSV 各 131 条，一条 divergence 对应一条记录）。
- C05-T01/T02/T03 回归检查：**43 / 44 / 44**（与 v5.2.1 一致）。
- Empty-Pop 事件数量：11。
- 直接 Trace 关联数量（empty-pop → squash/restore trace 链接）：**0**。
- 仅源码推断的关联数量：**11**（restore 机制由 ras.cc 推断，无 `ras_restore` 事件）。
- 无法关联的事件数量：**0**。
- depth_delta：128 × `+1`，3 × `+2`（三样本末尾最后一条 `pop`）。

## 5. 版本 Hash（实际计算）

- 上游 v5.2.1 ZIP：`9bf40bacffa186e5439f5cdfe7ab0a72eeace04cd347b72d836c9e02b69536ac`
- ras.cc：`6b0575b1d12df626cd7b905db3791650861f60bf9cf53e81a613f885e433ddd5`
- gem5 二进制：`776358ac8a50332c15408539787c7554512500ab689dfca9324ccdfbdb283f66`
- 最终 v5.2.2 ZIP 自身 Hash 写入外部
  `BPU_Final_Execution_Evidence_Package_v5_2_2_compact.zip.sha256`（不在 ZIP 内部
  SHA256SUMS.txt 中自引用）。