"""Bounded ARM SE and bare-metal checks. Run on an AArch64 build host from the gem5 root."""
import argparse
import gzip
import json
import os
from pathlib import Path
import subprocess as sp
import sys
from run import HERE, UNITS

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("directory", type=Path)
parser.add_argument("--units", nargs="+", choices=UNITS[1:], default=UNITS[1:])
args = parser.parse_args()
root = args.directory.resolve()
root.mkdir(parents=True, exist_ok=False)
elf = root / "probe"
sp.run(["gcc", "-nostdlib", "-static", "-o", elf, HERE / "probe.S"], check=True)
symbols = sp.check_output(["nm", "-n", elf], text=True)
(root / "symbols.txt").write_text(symbols)
pc = {fields[2]: int(fields[0], 16) for line in symbols.splitlines()
      if len(fields := line.split()) == 3}
target = pc["landing"]
mmu = root / "mmu.elf"
if "mmu-final" in args.units:
    sp.run(["gcc", "-nostdlib", "-static", "-Wl,-Ttext=0x80010000,--build-id=none",
            "-o", mmu, HERE / "mmu.S"], check=True)
    mmu_symbols = sp.check_output(["nm", "-n", mmu], text=True)
    (root / "mmu-symbols.txt").write_text(mmu_symbols)
    words = next(int(l.split()[0], 16) for l in mmu_symbols.splitlines()
                 if l.endswith(" words"))
else:
    words = 0
cases = {
    "BPU": ("M002", pc["load"] + 8, {}, '"applied":true'),
    "Cache": ("M001", target, {"BYTE_OFFSET": target % 64, "TARGET_VAS": hex(target)}, '"m001_inject"'),
    "Dispatch": ("M003", target, {}, "FAULT_APPLIED_IQ_FALSE_FULL"),
    "FPU": ("M001", pc["fp"], {}, '"fault_inject"'),
    "IDU": ("M001", target, {}, '"inject"'),
    "IEX": ("M001", target, {}, '"inject"'),
    "IFU": ("M001", target, {"VICTIM_PC": target + 4}, '"inject"'),
    "ISU": ("M003", pc["load"], {}, '"fault_inject"'),
    "RF_WB": ("M001", target, {"PRODUCER_PC": pc["producer"]}, "M001_INJECT"),
    "RNU": ("M001", target, {}, "M001_INJECT_SWAP"),
    "ROB": ("M001", target, {}, "inject_m001"),
    "lsu": ("CHAOSLSQFwd", 0, {"byteOffset": 0, "faultMask": 1}, "Site: store->load_forward, FaultType: bit_flip"),
    "mmu-final": ("M08", words, {"mmuTargetMode": "Read", "mmuM08PaXorMask": 8},
                  "mmu_fault_activate"),
}


def run(unit, phase):
    name = unit + "-" + phase
    out = root / name
    log = root / (name + ".log")
    cmd = [sys.executable, str(HERE / "run.py"), "--out", str(out),
           "--cmd", str(elf), "--unit", unit]
    if unit == "mmu-final":
        cmd[cmd.index(str(elf))] = str(mmu)
        if phase == "baseline":
            cmd[-1] = "off"
            cmd.extend(["--platform", "baremetal"])
    marker = ""
    if unit != "off" and phase != "baseline":
        model, address, extra, marker = cases[unit]
        if unit == "mmu-final":
            # The first translation is retried. The second supplies the
            # address actually consumed by this load on the frozen board.
            cmd.extend(["--ordinal", "2"])
        if unit == "Cache" and phase == "inject":
            # SE allocates a physical page independently of the ELF VA.
            # Select only the I-cache line observed by the matching control.
            events = root / "Cache-control/events.jsonl"
            rows = (json.loads(line) for line in events.read_text().splitlines())
            lines = {r["PA"] for r in rows if r.get("Event") in ("cache_hit", "cache_miss")
                     and int(r["pc"], 0) // 64 == target // 64}
            if len(lines) != 1:
                print("Cache: no unique control line", lines, flush=True)
                return False, False
            extra = dict(extra, TARGET_PAS=lines.pop())
        cmd.extend(["--model", model, "--pc", hex(address), "--params", json.dumps(extra)])
    if phase == "inject":
        cmd.append("--inject")
    with log.open("wb") as stream:
        proc = sp.Popen(cmd, stdout=stream, stderr=sp.STDOUT, start_new_session=True)
        try:
            code = proc.wait(timeout=60)
        except sp.TimeoutExpired:
            os.killpg(proc.pid, 9)
            proc.wait()
            code = 124
    text = log.read_text(errors="replace")
    traces = [p for p in out.glob("*") if p.suffix in (".jsonl", ".csv", ".log")]
    hit = bool(marker and any(marker in p.read_text(errors="replace") for p in traces))
    completed = code == 0 and "SE_DONE" in text and "MIDTERM_EXIT" in text
    if unit == "mmu-final":
        events = out / "prop_evt.txt.gz"
        if events.exists():
            with gzip.open(events, "rt") as stream:
                hit = any(marker in line for line in stream)
        expected = "34" if phase == "inject" else "0"
        completed = code == 0 and any(l.startswith("MMU_PROBE " + phase + " ")
                    and "m5" in l and l.endswith(" " + expected) for l in text.splitlines())
    print(name, "exit", code, "completed", completed, "marker", hit, flush=True)
    return completed, hit


if run("off", "baseline") != (True, False):
    sys.exit("baseline failed, see off-baseline.log")
missed = []
for unit in args.units:
    if unit == "mmu-final" and run(unit, "baseline") != (True, False):
        missed.append(unit + "-baseline")
        continue
    if run(unit, "control") != (True, False):
        missed.append(unit + "-control")
        continue
    if run(unit, "inject") != (True, True):
        missed.append(unit)
if missed:
    sys.exit("Check traces manually for " + ", ".join(missed))
