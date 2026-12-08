#!/usr/bin/env python3
"""Generate the 20 IFU Model x Context AArch64 SE workloads."""
import hashlib, json, os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src")
BUILD = os.path.join(ROOT, "build")
CC = "aarch64-openEuler-linux-gcc"
LD = os.path.join(SRC, "ifu.ld")
COMMON = os.path.join(SRC, "ifu_common.c")
N = 16

CFG = {
 "M001": {
  "C01": dict(A=10, K=9, reg=0, cls="Baseline Activation"),
  "C02": dict(A=31, K=17, reg=5, cls="Activation Variation"),
  "C03": dict(A=100, K=23, reg=0, cls="Limited Dependency"),
  "C04": dict(A=210, K=41, reg=0, cls="Extended Dependency"),
  "C05": dict(A=400, K=55, reg=0, cls="Control & Speculation"),
 },
 "M002": {
  "C01": dict(A=0x1001, B=0x2001, cls="Baseline Activation"),
  "C02": dict(A=0x1002, B=0x2002, cls="Activation Variation"),
  "C03": dict(A=0x1003, B=0x2003, cls="Limited Dependency"),
  "C04": dict(A=0x1004, B=0x2004, cls="Extended Dependency"),
  "C05": dict(A=0x1005, B=0x2005, cls="Control & Speculation"),
 },
 "M003": {
  "C01": dict(T=0x3101, D=0x4101, toff=24, doff=8, cls="Baseline Activation"),
  "C02": dict(T=0x3102, D=0x4102, toff=32, doff=8, cls="Activation Variation"),
  "C03": dict(T=0x3103, D=0x4103, toff=24, doff=12, cls="Limited Dependency"),
  "C04": dict(T=0x3104, D=0x4104, toff=28, doff=8, cls="Extended Dependency"),
  "C05": dict(T=0x3105, D=0x4105, toff=20, doff=4, cls="Control & Speculation"),
 },
 "M004": {
  "C01": dict(A=14, K=8, cls="Baseline Activation"),
  "C02": dict(A=20, K=11, cls="Activation Variation"),
  "C03": dict(A=31, K=14, cls="Limited Dependency"),
  "C04": dict(A=44, K=18, cls="Extended Dependency"),
  "C05": dict(A=57, K=23, cls="Control & Speculation"),
 },
}

class Seg:
    def __init__(self, name):
        self.name = name
        self.items = {}
    def add(self, off, text):
        assert off % 4 == 0, (self.name, off, text)
        assert off not in self.items, (self.name, off)
        self.items[off] = text
    def render(self):
        out = [".balign 64", self.name + ":"]
        cur = 0
        for off in sorted(self.items):
            while cur < off:
                out.append("\tnop")
                cur += 4
            out.append("\t" + self.items[off])
            cur = off + 4
        assert cur <= 64, (self.name, cur)
        return out

def head():
    return [".arch armv8-a", ".text", ".global _start", "_start:",
            "\tbl ifu_run", "\tbl ifu_print_mem"]

def tail(ctx):
    return [".section .rodata", ".global ifu_context",
            'ifu_context: .asciz "%s"' % ctx, ".ltorg"]

def asm_m001(ctx, c):
    r = c["reg"]; A = c["A"]; K = c["K"]
    s = Seg("ifu_seg")
    for o in (0, 4, 8):
        s.add(o, "nop")
    s.add(12, "cbnz x21, ifu_target_pc" if ctx == "C05" else "nop")
    s.add(16, "ifu_target_pc: add w3,w3,#0")
    s.add(20, "ifu_victim_pc: add w%d,w%d,#%d" % (r, r, K))
    s.add(24, "ifu_consumer_pc: add w%d,w%d,#7" % (r, r))
    o = 28
    if ctx == "C03":
        s.add(o, "movz w%d,#0x55" % r); o += 4
    elif ctx == "C04":
        s.add(o, "add w%d,w%d,#3" % (r, r)); o += 4
        s.add(o, "add w%d,w%d,#4" % (r, r)); o += 4
    s.add(o, "str x%d,[x12]" % r); o += 4
    s.add(o, "str x1,[x12,#8]"); o += 4
    s.add(o, "add x12,x12,#16"); o += 4
    s.add(o, "ifu_iter_pc: sub x20,x20,#1"); o += 4
    s.add(o, "cbnz x20, .Lprep"); o += 4
    s.add(o, "ret")
    body = ["ifu_run:", "\tldr x12, =ifu_output", "\tldr x1, =0xCAFE",
            "\tmov x20,#%d" % N, "\tmov x21,#1", "\tb .Lprep",
            "ifu_roi_start:"] + s.render() + ["ifu_roi_end:",
            ".Lprep: movz w%d,#%d" % (r, A), "\tb ifu_target_pc"]
    return head() + body + tail("IFU-M001-" + ctx)

def asm_m002(ctx, c):
    A = c["A"]; B = c["B"]
    a = Seg("ifu_a_segment")
    for o in (0, 4, 8):
        a.add(o, "nop")
    a.add(12, "cbnz x21, ifu_a_target_pc" if ctx == "C05" else "nop")
    a.add(16, "ifu_a_target_pc: movz w0,#%d" % A)
    a.add(20, "str x0,[x12]")
    a.add(24, "b ifu_target_pc")
    b = Seg("ifu_b_segment")
    for o in (0, 4, 8, 12):
        b.add(o, "nop")
    b.add(16, "ifu_target_pc: movz w0,#%d" % B)
    o = 20
    if ctx == "C03":
        b.add(o, "movz w0,#0x55"); o += 4
    elif ctx == "C04":
        b.add(o, "add w0,w0,#3"); o += 4
        b.add(o, "add w0,w0,#4"); o += 4
    b.add(o, "str x0,[x12,#8]"); o += 4
    b.add(o, "add x12,x12,#16"); o += 4
    b.add(o, "ifu_iter_pc: sub x20,x20,#1"); o += 4
    b.add(o, "cbnz x20, ifu_a_segment"); o += 4
    b.add(o, "ret")
    body = ["ifu_run:", "\tldr x12, =ifu_output", "\tldr x1, =0xCAFE",
            "\tmov x20,#%d" % N, "\tmov x21,#1", "\tb ifu_a_segment",
            "ifu_roi_start:"] + a.render() + b.render() + ["ifu_roi_end:"]
    return head() + body + tail("IFU-M002-" + ctx)

def asm_m003(ctx, c):
    T = c["T"]; D = c["D"]; toff = c["toff"]; doff = c["doff"]
    s = Seg("ifu_seg")
    s.add(doff, "ifu_donor_pc: movz w0,#%d" % D)
    s.add(toff, "ifu_target_pc: movz w0,#%d" % T)
    o = toff + 4
    if ctx == "C03":
        s.add(o, "movz w0,#0x55"); o += 4
    elif ctx == "C04":
        s.add(o, "add w0,w0,#3"); o += 4
        s.add(o, "add w0,w0,#4"); o += 4
    s.add(o, "str x0,[x12]"); o += 4
    s.add(o, "add x12,x12,#16"); o += 4
    s.add(o, "ifu_iter_pc: sub x20,x20,#1"); o += 4
    s.add(o, "cbnz x20, ifu_target_pc"); o += 4
    s.add(o, "ret")
    body = ["ifu_run:", "\tldr x12, =ifu_output", "\tmov x20,#%d" % N,
            "\tb ifu_target_pc", "ifu_roi_start:"] + s.render() + ["ifu_roi_end:"]
    return head() + body + tail("IFU-M003-" + ctx)

def asm_m004(ctx, c):
    A = c["A"]; K = c["K"]
    s = Seg("ifu_seg")
    for o in (0, 4, 8):
        s.add(o, "nop")
    s.add(12, "cbnz x21, ifu_target_pc" if ctx == "C05" else "nop")
    s.add(16, "ifu_target_pc: add w0,w0,#%d" % K)
    s.add(20, "ifu_consumer_pc: add w0,w0,#7")
    o = 24
    if ctx == "C03":
        s.add(o, "movz w0,#0x55"); o += 4
    elif ctx == "C04":
        s.add(o, "add w0,w0,#3"); o += 4
        s.add(o, "add w0,w0,#4"); o += 4
    s.add(o, "str x0,[x12]"); o += 4
    s.add(o, "str x1,[x12,#8]"); o += 4
    s.add(o, "add x12,x12,#16"); o += 4
    s.add(o, "ifu_iter_pc: sub x20,x20,#1"); o += 4
    s.add(o, "cbnz x20, .Lprep"); o += 4
    s.add(o, "ret")
    body = ["ifu_run:", "\tldr x12, =ifu_output", "\tldr x1, =0xCAFE",
            "\tmov x20,#%d" % N, "\tmov x21,#1", "\tb .Lprep",
            "ifu_roi_start:"] + s.render() + ["ifu_roi_end:",
            ".Lprep: movz w0,#%d" % A, "\tb ifu_target_pc"]
    return head() + body + tail("IFU-M004-" + ctx)

BUILDERS = {"M001": asm_m001, "M002": asm_m002,
            "M003": asm_m003, "M004": asm_m004}

def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise SystemExit("cmd failed: %s\n%s\n%s" % (" ".join(cmd),
                                                    p.stdout, p.stderr))
    return p.stdout

def symbols(elf):
    out = run(["llvm-nm", "-n", elf])
    sym = {}
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 3:
            sym[parts[2]] = int(parts[0], 16)
    return sym

def disasm(elf):
    return run(["llvm-objdump", "-d", "--no-show-raw-insn", elf])

def opcode_at(dis, pc):
    pat = re.compile(r"^\s*%x:\s+(.*)$" % pc)
    for line in dis.splitlines():
        m = pat.match(line)
        if m:
            return m.group(1).strip()
    return ""

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()

def expected(model, ctx, c):
    extra = 7 if ctx == "C04" else 0
    if model == "M001":
        if ctx == "C03":
            return (0x55, 0xCAFE), (0x55, 0xCAFE)
        return ((c["A"] + c["K"] + 7 + extra, 0xCAFE),
                (c["A"] + 7 + extra, 0xCAFE))
    if model == "M002":
        if ctx == "C03":
            return (c["A"], 0x55), (c["A"], 0x55)
        return ((c["A"], c["B"] + extra), (c["A"], c["A"] + extra))
    if model == "M003":
        if ctx == "C03":
            return (0x55, 0), (0x55, 0)
        return ((c["T"] + extra, 0), (c["D"] + extra, 0))
    if model == "M004":
        if ctx == "C03":
            return (0x55, 0xCAFE), (0x55, 0xCAFE)
        return ((c["A"] + c["K"] + 7 + extra, 0xCAFE),
                (c["A"] + c["K"] + 7 + extra, 0xCAFE))
    raise KeyError(model)

def make(model, ctx):
    c = CFG[model][ctx]
    asm = BUILDERS[model](ctx, c)
    name = "%s-%s" % (model, ctx)
    src = os.path.join(SRC, name + ".S")
    elf = os.path.join(BUILD, name + ".elf")
    with open(src, "w") as f:
        f.write("\n".join(asm) + "\n")
    run([CC, "-nostdlib", "-nostartfiles", "-static", "-ffreestanding",
         "-march=armv8-a", "-O2", "-T", LD, "-o", elf, src, COMMON])
    sym = symbols(elf)
    dis = disasm(elf)
    for need in ("ifu_run", "ifu_roi_start", "ifu_roi_end",
                 "ifu_target_pc", "ifu_iter_pc"):
        if need not in sym:
            raise SystemExit("%s missing %s" % (name, need))
    tgt = sym["ifu_target_pc"]
    seg = tgt & ~63
    if model == "M002":
        aseg = sym["ifu_a_segment"]; bseg = sym["ifu_b_segment"]
        if (sym["ifu_a_target_pc"] & 63) != (tgt & 63):
            raise SystemExit("%s A/B slot mismatch" % name)
        seg = bseg
    if model == "M003":
        if (sym["ifu_donor_pc"] & ~63) != seg:
            raise SystemExit("%s donor not same segment" % name)
        if (sym["ifu_donor_pc"] & 63) == (tgt & 63):
            raise SystemExit("%s donor same slot" % name)
    if model == "M001":
        if (sym["ifu_victim_pc"] & ~63) != seg or \
           (sym["ifu_consumer_pc"] & ~63) != seg:
            raise SystemExit("%s P/P+4/P+8 cross segment" % name)
    (ctrl, caux), (flt, faux) = expected(model, ctx, c)
    return {
        "sample_id": name, "model": model, "context": ctx,
        "context_class": c["cls"], "workload_id": "IFU-W0%d" %
        (["M001", "M002", "M003", "M004"].index(model) + 1),
        "source": os.path.relpath(src, ROOT), "elf": os.path.relpath(elf, ROOT),
        "elf_sha256": sha256(elf),
        "target_pc": "0x%016X" % tgt,
        "target_segment": "0x%016X" % seg,
        "target_offset": tgt & 63,
        "victim_pc": "0x%016X" % sym.get("ifu_victim_pc", 0),
        "donor_pc": "0x%016X" % sym.get("ifu_donor_pc", 0),
        "prev_pc": "0x%016X" % sym.get("ifu_a_target_pc", 0),
        "consumer_pc": "0x%016X" % sym.get("ifu_consumer_pc", 0),
        "roi_start": "0x%016X" % sym["ifu_roi_start"],
        "roi_end": "0x%016X" % sym["ifu_roi_end"],
        "iter_pc": "0x%016X" % sym["ifu_iter_pc"],
        "target_opcode": opcode_at(dis, tgt),
        "victim_opcode": opcode_at(dis, sym.get("ifu_victim_pc", 0)),
        "donor_opcode": opcode_at(dis, sym.get("ifu_donor_pc", 0)),
        "expected_control_hex": "0x%016X" % ctrl,
        "expected_fault_hex": "0x%016X" % flt,
        "expected_control_pair": ["0x%016X" % ctrl, "0x%016X" % caux],
        "expected_fault_pair": ["0x%016X" % flt, "0x%016X" % faux],
        "episodes": N, "seed": "N/A_DETERMINISTIC",
        "selector_mode": "ORDINAL",
    }

def main():
    os.makedirs(BUILD, exist_ok=True)
    rows = []
    for model in ("M001", "M002", "M003", "M004"):
        for ctx in ("C01", "C02", "C03", "C04", "C05"):
            r = make(model, ctx)
            rows.append(r)
            print(r["sample_id"], r["target_pc"], r["target_opcode"],
                  r["expected_control_hex"], r["expected_fault_hex"])
    with open(os.path.join(ROOT, "manifest.json"), "w") as f:
        json.dump({"spec": "IFU_WHEN_5x3_2026-12-03", "episodes": N,
                   "cases": rows}, f, indent=2)
    print("wrote", len(rows), "workloads")

if __name__ == "__main__":
    main()
