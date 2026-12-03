#!/usr/bin/env python3
"""R7 M004 C03-SW memory-read identity and version audit."""
import csv
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "/home/sdc/gem5-fi-Cache/results/evidence_supplement_R1"
RES = os.path.join(BASE, "m004_c03sw")
OUT = os.path.join(BASE, "evidence")
os.makedirs(OUT, exist_ok=True)
MAN = json.load(open(os.path.join(ROOT, "workloads/build/manifest.json")))
REC = next(r for r in MAN if r.get("ContextID") == "C03-SW")
SYMS = REC["symbols"]
TARGETS = REC["cachefi"]["target_lines"]


def load(p):
    return [json.loads(l) for l in open(p)]


def oracle(path):
    p = os.path.join(path, "stdout.txt")
    v = []
    for line in open(p):
        line = line.strip()
        if len(line) == 16 and all(c in "0123456789abcdef" for c in line):
            v.append(line)
    return v[-1] if v else None


rows = []
vers = []
for t in ("T01", "T02", "T03"):
    p = os.path.join(RES, t)
    ev = load(os.path.join(p, "trace.jsonl"))
    inj = next(e for e in ev if e["Event"] == "m004_inject")
    pa = inj["PA"]
    line = int(pa, 16)
    j = TARGETS.index(line)
    pcs = {k: SYMS[k + str(j)] for k in
           ("sw_load_pc", "sw_consume_pc", "sw_overwrite_pc", "sw_final_pc")}
    wr = next(e for e in ev if e["Event"] == "m004_backing_store_write"
              and e.get("PA") == pa and e.get("corrupt_payload_visible") == 1)
    ver = wr.get("BackingStoreVersion")
    rd = next(e for e in ev if e["Event"] == "m004_memory_read_response"
              and e.get("PA") == pa and e["EventID"] > inj["EventID"]
              and e.get("BackingStoreVersion") not in (None, "", 0, "0")
              and e.get("cold_read_byte") == wr.get("backing_store_byte"))
    rid, pid = rd.get("RequestID"), rd.get("PacketID")
    l2 = next(e for e in ev if e["Event"] == "line_fill"
              and e.get("PA") == pa and "l2" in (e.get("Cache") or "")
              and e.get("RequestID") == rid and e.get("PacketID") == pid
              and e["EventID"] > rd["EventID"])
    m2 = next(e for e in ev if e["Event"] == "mshr_target_service"
              and e.get("PA") == pa and e.get("RequestID") == rid
              and e.get("PacketID") == pid and e["EventID"] > l2["EventID"])
    l1 = next(e for e in ev if e["Event"] == "line_fill"
              and e.get("PA") == pa and "dcache" in (e.get("Cache") or "")
              and e.get("RequestID") == rid and e.get("PacketID") == pid
              and e["EventID"] > m2["EventID"])
    m1 = next(e for e in ev if e["Event"] == "mshr_target_service"
              and e.get("PA") == pa and e.get("RequestID") == rid
              and e.get("PacketID") == pid and e["EventID"] > l1["EventID"])
    ld = next(e for e in ev if e["Event"] == "cpu_load_packet_received"
              and e.get("RequestID") == rid and e.get("PacketID") == pid
              and e["EventID"] > m1["EventID"])

    def at(pc):
        return lambda e: e.get("pc") and int(e["pc"], 16) == pc
    lwb = next(e for e in ev if e["Event"] == "load_result_writeback"
               and e.get("DynInstSeqNum") == ld.get("DynInstSeqNum"))
    cs = next((e for e in ev if e["Event"] == "cpu_src_read"
               and at(pcs["sw_consume_pc"])(e)
               and e.get("src_arch_reg") == 0), {})
    cw = next((e for e in ev if e["Event"] == "consumer_writeback"
               and at(pcs["sw_consume_pc"])(e)), {})
    ow = next((e for e in ev if e["Event"] == "consumer_writeback"
               and at(pcs["sw_overwrite_pc"])(e)), {})
    fs = next((e for e in ev if e["Event"] == "cpu_src_read"
               and at(pcs["sw_final_pc"])(e)
               and e.get("src_arch_reg") == 3), {})
    rows.append(dict(
        TimingID=t, FaultLine=pa, InjectEventID=inj["EventID"],
        WriteEventID=wr["EventID"], WritePacketID=wr.get("PacketID"),
        BackingStoreVersion=ver, WriteByte=wr.get("backing_store_byte"),
        ReadResponseEventID=rd["EventID"], ReadRequestID=rid,
        ReadPacketID=pid, ReadByte=rd.get("cold_read_byte"),
        SourceWriteEventID=rd.get("SourceBackingStoreWriteEventID"),
        L2FillEventID=l2["EventID"], L2FillRequestID=l2.get("RequestID"),
        L2FillPacketID=l2.get("PacketID"),
        L2FillEpoch=l2.get("line_epoch"), L2FillByte=l2.get("installed_byte"),
        L2MshrEventID=m2["EventID"],
        L1DFillEventID=l1["EventID"], L1DFillRequestID=l1.get("RequestID"),
        L1DFillPacketID=l1.get("PacketID"),
        L1DFillEpoch=l1.get("line_epoch"),
        L1DFillByte=l1.get("installed_byte"),
        L1DMshrEventID=m1["EventID"],
        CpuLoadEventID=ld["EventID"], CpuLoadRequestID=ld.get("RequestID"),
        CpuLoadPacketID=ld.get("PacketID"),
        CpuLoadValue=ld.get("target_byte_value"),
        CpuLoadDynInst=ld.get("DynInstSeqNum"),
        CpuLoadDestPhys=lwb.get("dest_phys_reg"),
        LoadWBValue=lwb.get("new"),
        ConsumeEventID=cs.get("EventID"), ConsumeValue=cs.get("src_value"),
        ConsumeWBEventID=cw.get("EventID"), ConsumeWBNew=cw.get("new"),
        OverwriteEventID=ow.get("EventID"), OverwriteNew=ow.get("new"),
        FinalSrcEventID=fs.get("EventID"), FinalSrcValue=fs.get("src_value"),
        Oracle=oracle(p),
        ChainComplete=("TRUE" if (wr and rd and l2 and m2 and l1 and m1 and ld
                                  and rd.get("SourceBackingStoreWriteEventID")
                                  == wr["EventID"]) else "FALSE")))
    vers.append(dict(TimingID=t, PA=pa, BackingStoreVersion=ver,
                     WriteEventID=wr["EventID"],
                     WritePacketID=wr.get("PacketID"),
                     WriteByte=wr.get("backing_store_byte"),
                     ReadEventID=rd["EventID"],
                     ReadPacketID=rd.get("PacketID"),
                     ReadByte=rd.get("cold_read_byte"),
                     SourceWriteEventID=rd.get("SourceBackingStoreWriteEventID"),
                     Match=("TRUE" if wr.get("backing_store_byte") ==
                            rd.get("cold_read_byte") == rd.get("cold_read_byte")
                            and rd.get("SourceBackingStoreWriteEventID")
                            == wr["EventID"] else "FALSE")))

with open(os.path.join(OUT, "M004_C03SW_Memory_Read_Identity.csv"), "w",
          newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)
with open(os.path.join(OUT, "M004_C03SW_Memory_Version_Audit.csv"), "w",
          newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(vers[0].keys()))
    w.writeheader()
    w.writerows(vers)
for r in rows:
    print(r["TimingID"], r["FaultLine"], "ver", r["BackingStoreVersion"],
          "read", r["ReadByte"], "fill", r["L2FillByte"],
          "load", r["CpuLoadValue"], "chain", r["ChainComplete"])
for v in vers:
    print(v)
