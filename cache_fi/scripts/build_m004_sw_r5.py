#!/usr/bin/env python3
"""C03-SW propagation and memory-vs-application evidence."""
import csv
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "evidence_R5")
os.makedirs(OUT, exist_ok=True)
CTRL = os.path.join(ROOT, "results_R5/m004_sw/control")
man = json.load(open(os.path.join(ROOT, "workloads/build/manifest.json")))
rec = [r for r in man if r["ModelID"] == "CACHE-M004"
       and r["ContextID"] == "C03-SW"][0]
syms = rec["symbols"]
targets = rec["cachefi"]["target_lines"]


def oracle(path):
    p = os.path.join(path, "stdout.txt")
    v = re.findall(r"^[0-9a-f]{16}$", open(p).read(), re.M)
    return v[-1] if v else None


def events(path):
    return [json.loads(l) for l in open(os.path.join(path, "trace.jsonl"))]


ctrl_oracle = oracle(CTRL)
prop = []
memapp = []
for t in ("T01", "T02", "T03"):
    path = os.path.join(ROOT, "results_R5/m004_sw/faults", t)
    ev = events(path)
    inj = next(e for e in ev if e["Event"] == "m004_inject")
    pid = inj.get("PacketID")
    line = int(inj["PA"], 16)
    j = targets.index(line)
    pcs = {k: syms[k + str(j)] for k in
           ("sw_load_pc", "sw_consume_pc", "sw_overwrite_pc", "sw_final_pc")}

    def first(name, pred=lambda e: True):
        return next((e for e in ev if e["Event"] == name and pred(e)), None)

    def at(pc):
        return lambda e: e.get("pc") and int(e["pc"], 16) == pc
    pa = inj["PA"]
    enq = first("m004_writebuffer_enqueue",
                lambda e: e.get("PA") == pa and e["EventID"] > inj["EventID"])
    snd = first("m004_writebuffer_send",
                lambda e: e.get("PA") == pa and e["EventID"] > inj["EventID"])
    mem = first("m004_memctrl_accept",
                lambda e: e.get("PA") == pa
                and e.get("payload_byte") == inj.get("payload_after"))
    bsw = first("m004_backing_store_write",
                lambda e: e.get("PA") == pa
                and e.get("corrupt_payload_visible") == 1)
    crs = first("m004_cold_read_source",
                lambda e: e.get("PA") == pa
                and e.get("corrupt_bit_seen") == 1)
    crc = first("m004_cold_read_corrupt")
    ld = first("cpu_load_packet_received", at(pcs["sw_load_pc"]))
    cs = [e for e in ev if e["Event"] == "cpu_src_read"
          and at(pcs["sw_consume_pc"])(e) and e.get("src_arch_reg") == 0]
    cw = first("consumer_writeback", at(pcs["sw_consume_pc"]))
    ow = first("consumer_writeback", at(pcs["sw_overwrite_pc"]))
    fs = [e for e in ev if e["Event"] == "cpu_src_read"
          and at(pcs["sw_final_pc"])(e) and e.get("src_arch_reg") == 3]
    commits = [e for e in ev if e["Event"] == "commit"]
    end = first("run_end")
    prop.append(dict(
        TimingID=t, FaultLine=inj["PA"], LineIndex=j,
        InjectEventID=inj["EventID"], PacketID=pid,
        PayloadBefore=inj.get("payload_before"),
        PayloadAfter=inj.get("payload_after"),
        WBEnqueueEventID=(enq or {}).get("EventID"),
        WBSendEventID=(snd or {}).get("EventID"),
        MemCtrlAcceptEventID=(mem or {}).get("EventID"),
        MemCtrlPayloadByte=(mem or {}).get("payload_byte"),
        BackingStoreEventID=(bsw or {}).get("EventID"),
        BackingStoreByte=(bsw or {}).get("backing_store_byte"),
        ColdReadSourceEventID=(crs or {}).get("EventID"),
        ColdReadByte=((crs or {}).get("cold_read_byte")
                      or (ld or {}).get("target_byte_value")),
        ColdReadByteSource=("memory_read" if crs else "not_logged_use_load"),
        ColdReadCorruptEventID=(crc or {}).get("EventID"),
        LoadEventID=(ld or {}).get("EventID"),
        LoadDynInst=(ld or {}).get("DynInstSeqNum"),
        LoadValue=(ld or {}).get("target_byte_value"),
        ConsumeSrcEventID=cs[0]["EventID"] if cs else None,
        ConsumeSrcValue=cs[0].get("src_value") if cs else None,
        ConsumeWBEventID=(cw or {}).get("EventID"),
        ConsumeWBNew=(cw or {}).get("new"),
        OverwriteWBEventID=(ow or {}).get("EventID"),
        OverwriteWBNew=(ow or {}).get("new"),
        FinalSrcEventID=fs[0]["EventID"] if fs else None,
        FinalSrcValue=fs[0].get("src_value") if fs else None,
        Commits=len(commits), Oracle=oracle(path),
        Applied=end.get("applied_total")))
    memory_corrupt = bool(bsw and bsw.get("corrupt_payload_visible") == 1)
    app_diff = oracle(path) != ctrl_oracle
    tainted_consumed = bool(cw and cs and (cw.get("new") !=
                                          (ow or {}).get("new")))
    memapp.append(dict(
        TimingID=t, FaultLine=inj["PA"], PacketID=pid,
        ControlOracle=ctrl_oracle, FaultOracle=oracle(path),
        MemoryCorrupted=("TRUE" if memory_corrupt else "FALSE"),
        BackingStoreByte=(bsw or {}).get("backing_store_byte"),
        ColdReadByte=((crs or {}).get("cold_read_byte")
                      or (ld or {}).get("target_byte_value")),
        LoadValue=(ld or {}).get("target_byte_value"),
        TaintedValueConsumed=("TRUE" if tainted_consumed else "FALSE"),
        ConsumeWBNew=(cw or {}).get("new"),
        OverwriteWBNew=(ow or {}).get("new"),
        ApplicationOutputDifferent=("TRUE" if app_diff else "FALSE"),
        Classification=("Application-output Masked but Memory Corrupted"
                        if memory_corrupt and not app_diff
                        else "SDC" if app_diff else "UNKNOWN")))

with open(os.path.join(OUT, "M004_C03_SW_Propagation_Evidence.csv"), "w",
          newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(prop[0].keys()))
    w.writeheader()
    w.writerows(prop)
with open(os.path.join(OUT, "M004_C03_SW_Memory_vs_Application.csv"), "w",
          newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(memapp[0].keys()))
    w.writeheader()
    w.writerows(memapp)
print("control", ctrl_oracle)
for r in memapp:
    print(r)
