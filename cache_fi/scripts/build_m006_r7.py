#!/usr/bin/env python3
"""R7 M006 C04 PRF dependency and instruction map."""
import csv
import json
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = "/home/sdc/gem5-fi-Cache/results/evidence_supplement_R1"
RES = os.path.join(BASE, "m006_c04")
OUT = os.path.join(BASE, "evidence")
os.makedirs(OUT, exist_ok=True)
MAN = json.load(open(os.path.join(ROOT, "workloads/build/manifest.json")))
REC = next(r for r in MAN if r.get("ModelID") == "CACHE-M006"
           and r.get("ContextID") == "C04")
SYMS = REC["symbols"]
ELF = REC["ELF"]

# static disassembly for mnemonics
dis = {}
out = subprocess.run(["llvm-objdump", "-d", ELF], capture_output=True,
                     text=True).stdout
for line in out.splitlines():
    f = line.split(":", 1)
    if len(f) == 2 and f[0].strip():
        try:
            a = int(f[0].strip(), 16)
        except ValueError:
            continue
        dis[a] = f[1].strip()


def load(p):
    return [json.loads(l) for l in open(p)]


def oracle(path):
    v = []
    for line in open(os.path.join(path, "stdout.txt")):
        line = line.strip()
        if len(line) == 16 and all(c in "0123456789abcdef" for c in line):
            v.append(line)
    return v[-1] if v else None


def first_dyn_at(ev, pc):
    for e in ev:
        if e.get("Event") == "commit" and e.get("pc") and \
                int(e["pc"], 16) == pc:
            return e.get("DynInstSeqNum")
    return None


def by_dyn(ev, name, dyn, pc=None):
    for e in ev:
        if e.get("Event") != name or e.get("DynInstSeqNum") != dyn:
            continue
        if pc is not None and (not e.get("pc") or int(e["pc"], 16) != pc):
            continue
        return e
    return {}


rows = []
imap = []
ctrl_oracle = None
for t in ("control", "T01", "T02", "T03"):
    p = os.path.join(RES, t)
    ev = load(os.path.join(p, "trace.jsonl"))
    orc = oracle(p)
    if t == "control":
        ctrl_oracle = orc
    for g in range(4):
        l1pc = SYMS["B_probe_pc%d" % g]
        l2pc = l1pc + 4
        addpc = l1pc + 8
        finpc = SYMS["cons_pc%d" % g]
        d1 = first_dyn_at(ev, l1pc)
        d2 = first_dyn_at(ev, l2pc)
        dadd = first_dyn_at(ev, addpc)
        dfin = first_dyn_at(ev, finpc)
        pl1 = by_dyn(ev, "cpu_load_packet_received", d1)
        w1 = by_dyn(ev, "load_result_writeback", d1)
        pl2 = by_dyn(ev, "cpu_load_packet_received", d2)
        w2 = by_dyn(ev, "load_result_writeback", d2)
        add_srcs = [e for e in ev if e.get("Event") == "cpu_src_read"
                    and e.get("DynInstSeqNum") == dadd]
        addwb = by_dyn(ev, "consumer_writeback", dadd)
        addcm = by_dyn(ev, "commit", dadd)
        fin_srcs = [e for e in ev if e.get("Event") == "cpu_src_read"
                    and e.get("DynInstSeqNum") == dfin]
        finwb = by_dyn(ev, "consumer_writeback", dfin)
        fincm = by_dyn(ev, "commit", dfin)
        s1 = next((e for e in add_srcs if e.get("src_arch_reg") == 0), {})
        s2 = next((e for e in add_srcs if e.get("src_arch_reg") == 2), {})
        fx0 = next((e for e in fin_srcs if e.get("src_arch_reg") == 0), {})
        match = (addwb.get("dest_phys_reg") is not None and
                 addwb.get("dest_phys_reg") == fx0.get("src_phys_reg"))
        rows.append(dict(
            TimingID=t, Group=g,
            Load1PC="0x%x" % l1pc, Load1Dyn=d1,
            Load1PA=pl1.get("PA"), Load1Req=pl1.get("RequestID"),
            Load1Packet=pl1.get("PacketID"), Load1DestPhys=w1.get("dest_phys_reg"),
            Load1Value=w1.get("new"),
            Load2PC="0x%x" % l2pc, Load2Dyn=d2,
            Load2PA=pl2.get("PA"), Load2Req=pl2.get("RequestID"),
            Load2Packet=pl2.get("PacketID"), Load2DestPhys=w2.get("dest_phys_reg"),
            Load2Value=w2.get("new"),
            AddPC="0x%x" % addpc, AddDyn=dadd,
            AddSrc1Phys=s2.get("src_phys_reg"), AddSrc1Value=s2.get("src_value"),
            AddSrc2Phys=s1.get("src_phys_reg"), AddSrc2Value=s1.get("src_value"),
            AddDestPhys=addwb.get("dest_phys_reg"), AddNew=addwb.get("new"),
            AddCommitEvent=addcm.get("EventID"),
            FinalPC="0x%x" % finpc, FinalDyn=dfin,
            FinalX0Phys=fx0.get("src_phys_reg"), FinalX0Value=fx0.get("src_value"),
            FinalDestPhys=finwb.get("dest_phys_reg"), FinalNew=finwb.get("new"),
            FinalCommitEvent=fincm.get("EventID"),
            PhysMatch=("TRUE" if match else "FALSE"),
            Oracle=orc, ControlOracle=ctrl_oracle,
            Classification=("Performance-only"
                            if t != "control" and orc == ctrl_oracle else
                            ("CONTROL_BASELINE" if t == "control" else
                             "CHECK_ORACLE"))))
        for role, pc, dyn in (("Load1", l1pc, d1), ("Load2", l2pc, d2),
                              ("IntermediateADD", addpc, dadd),
                              ("FinalADD", finpc, dfin)):
            imap.append(dict(TimingID=t, Group=g, Role=role,
                             PC="0x%x" % pc,
                             Mnemonic=dis.get(pc, "").split()[0]
                             if dis.get(pc) else "",
                             Disasm=dis.get(pc, ""), DynInstSeqNum=dyn))

with open(os.path.join(OUT, "M006_C04_PRF_Dependency.csv"), "w",
          newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)
with open(os.path.join(OUT, "M006_C04_Instruction_Map.csv"), "w",
          newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(imap[0].keys()))
    w.writeheader()
    w.writerows(imap)
print("rows", len(rows), "imap", len(imap))
for r in rows:
    print(r["TimingID"], r["Group"], "L1", r["Load1DestPhys"],
          r["Load1Value"], "L2", r["Load2DestPhys"], r["Load2Value"],
          "ADD", r["AddSrc1Phys"], r["AddSrc2Phys"], "->",
          r["AddDestPhys"], r["AddNew"], "FIN x0", r["FinalX0Phys"],
          "match", r["PhysMatch"], "oracle", r["Oracle"])
