"""13-unit telemetry capability coverage matrix (honest, adapter-derived)."""
import csv
from pathlib import Path

COLS = [
    "unit", "trace_file", "injection_count", "injection_detail",
    "activation_flag", "propagation_chain", "register_fields",
    "memory_fields", "commit_fields", "program_output", "exit_status",
    "runtime_alarm", "adapter_level", "notes",
]

# Values: yes / partial / no / N/A
ROWS = [
    ("BPU", "events.jsonl", "yes", "partial", "yes", "no", "no", "no",
     "partial", "stdout(SE_DONE)", "yes", "log_scan_only", "generic",
     "applied/eligible/predictor/PC/seq 可解析；下游传播链未实现"),
    ("Cache", "events.jsonl", "yes", "partial", "yes", "no", "no",
     "partial(PA/set/way)", "partial", "stdout(SE_DONE)", "yes",
     "log_scan_only", "generic",
     "Event/ModelID/PA/Applied/Consumed 可解析；无统一传播链"),
    ("Dispatch", "events.csv", "yes", "partial", "yes", "no", "partial",
     "partial(LqIdx)", "partial", "stdout(SE_DONE)", "yes",
     "log_scan_only", "generic", "EventType/PC/Seq/Applied/IQ/LQ 字段可解析"),
    ("FPU", "events.jsonl", "yes", "yes(normal/faulty)", "yes", "no", "partial",
     "no", "partial", "stdout(SE_DONE)", "yes", "log_scan_only", "generic",
     "inject 事件含 normal/faulty/lane；下游传播未建模"),
    ("IDU", "events.jsonl", "yes", "yes", "yes", "yes(DIRECT)",
     "yes(arch/phys/value)", "yes(store consumer)", "yes", "stdout(RESULT)",
     "yes", "log_scan_only", "deep",
     "inject/inst_built/rename/retire/consumer 完整事件链"),
    ("IEX", "events.jsonl", "yes", "yes(normal/faulty/a/b)", "yes",
     "yes(DIRECT)", "yes(arch/phys/value)", "no", "yes", "stdout(RESULT)",
     "yes", "log_scan_only", "deep",
     "inject/writeback/consumer/writeback/commit/parent 关联完整"),
    ("IFU", "events.jsonl", "yes", "partial", "yes", "no", "no", "no",
     "partial", "stdout(SE_DONE)", "yes", "log_scan_only", "generic",
     "inject 事件可计数；下游传播未建模"),
    ("ISU", "isu_trace.jsonl", "yes", "partial", "yes", "no", "partial",
     "no", "partial", "stdout(SE_DONE)", "yes", "log_scan_only", "generic",
     "fault_inject 事件可解析；无统一传播链"),
    ("RF_WB", "events.csv", "yes", "partial", "yes", "no", "yes(phys/value)",
     "no", "partial", "stdout(SE_DONE)", "yes", "log_scan_only", "generic",
     "M001_INJECT/CONSUMER_READ 字段可解析"),
    ("RNU", "events.csv", "yes", "partial", "yes", "no",
     "yes(arch/phys)", "no", "partial", "stdout(SE_DONE)", "yes",
     "log_scan_only", "generic", "M001_INJECT_SWAP/ELIGIBLE 事件可解析"),
    ("ROB", "rob_fault_events.csv", "yes", "partial", "yes", "no",
     "partial", "no", "partial", "stdout(SE_DONE)", "yes",
     "log_scan_only", "generic", "inject_m001/eligible 事件可解析"),
    ("lsu", "lsq_fwd_injections.log", "yes", "partial(日志行)", "yes", "no",
     "no", "partial(Vaddr/Mask)", "no", "stdout(SE_DONE)", "yes",
     "log_scan_only", "generic", "注入日志行可解析；无结构化事件链"),
    ("mmu-final", "prop_evt.txt.gz", "yes", "yes", "yes", "yes(DIRECT)",
     "partial(field int:XX)", "yes(VA/PA/req/resp)", "yes",
     "system.terminal/MMU_PROBE", "yes", "m5_fail", "deep",
     "activate/translation_result/lsu_request/response/writeback/commit/consumer 完整"),
]


def export_coverage(path):
    with Path(path).open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(COLS)
        for r in ROWS:
            w.writerow(r)
    return Path(path)
