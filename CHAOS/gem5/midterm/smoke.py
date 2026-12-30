"""Bounded ARM SE and bare-metal checks. Run on an AArch64 build host from the gem5 root."""
import argparse
import gzip
import json
import os
from pathlib import Path
import shlex
import subprocess as sp
import sys

from run import HERE, UNITS
from evidence_validation import (
    PASS, FAIL, INCOMPLETE, as_int, load_run_config, load_trace,
    read_jsonl_strict, read_prop_events_strict, trace_integrity,
    validate_baseline, validate_generic,
)
from idu_evidence import validate_idu
from mmu_evidence import validate_mmu

MARKERS = {
    "BPU": '"applied":true',
    "Cache": '"m001_inject"',
    "Dispatch": "FAULT_APPLIED_IQ_FALSE_FULL",
    "FPU": '"fault_inject"',
    "IDU": '"inject"',
    "IEX": '"inject"',
    "IFU": '"inject"',
    "ISU": '"fault_inject"',
    "RF_WB": "M001_INJECT",
    "RNU": "M001_INJECT_SWAP",
    "ROB": "inject_m001",
    "lsu": "Site: store->load_forward, FaultType: bit_flip",
    "mmu-final": "mmu_fault_activate",
}


def read_jsonl(path):
    rows, status, errors = read_jsonl_strict(path, str(path))
    if status != PASS:
        raise RuntimeError("; ".join(errors))
    return rows


def read_prop_events(path):
    rows, status, errors = read_prop_events_strict(path)
    if status != PASS:
        raise RuntimeError("; ".join(errors))
    return rows


def same_addr(a, b):
    try:
        return int(str(a), 16) == int(str(b), 16)
    except ValueError:
        return False


def idu_ordinal_from_control(path):
    rows = read_jsonl(path)
    for row in rows:
        if row.get("type") == "eligible_retired" and row.get("retired"):
            return (int(row["eligible_ordinal"]), int(row["seq"]),
                    row.get("dst0_value"))
    raise RuntimeError("IDU control trace has no retired eligible instance")


def validate_run_evidence(out, unit, phase, ordinal=None, model=None,
                          control_dir=None):
    out = Path(out)
    if phase == "baseline":
        expected = None if unit in ("off", "mmu-final") else model
        return validate_baseline(out, expected)
    if unit == "mmu-final":
        return validate_mmu(out, inject=(phase in ("inject", "masked")),
                            ordinal=ordinal if ordinal is not None else 2)
    if unit == "IDU":
        if phase == "control":
            ok, info = validate_generic(out, "IDU", "control", model,
                                        ordinal if phase == "masked" else None)
            if ok:
                rows, _, _ = read_jsonl_strict(out / "events.jsonl", "IDU events")
                if rows is None or not any(r.get("type") == "eligible_retired"
                                           and r.get("retired") for r in rows):
                    return False, dict(info, status=FAIL,
                                       errors=info.get("errors", []) +
                                       ["IDU control has no retired instance"])
            return ok, info
        inject_path = out / "events.jsonl"
        if control_dir is not None:
            control_path = Path(control_dir) / "events.jsonl"
        else:
            control_path = out.parent / "IDU-control" / "events.jsonl"
        return validate_idu(control_path, inject_path, ordinal,
                            masked=(phase == "masked"))
    return validate_generic(out, unit, phase, model, ordinal, control_dir)


root = None
elf = None
mmu = None
target = None
words = 0
cases = {}


def run(unit, phase, ordinal=None, name=None, expect_masked=False):
    name = name or unit + "-" + phase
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
    model_expected = None
    if unit != "off" and phase != "baseline":
        model, address, extra, marker = cases[unit]
        model_expected = model
        if phase == "inject":
            if unit == "mmu-final" and ordinal is None:
                # The first translation is retried. The second supplies the
                # address actually consumed by this load on the frozen board.
                ordinal = 2
            elif unit == "IDU" and ordinal is None:
                ordinal, seq, value = idu_ordinal_from_control(
                    root / "IDU-control" / "events.jsonl")
                print("IDU calibrated ordinal", ordinal, "seq", seq,
                      "control_dst0", value, flush=True)
        if ordinal is not None:
            cmd.extend(["--ordinal", str(ordinal)])
        if unit == "Cache" and phase == "inject":
            events = root / "Cache-control" / "events.jsonl"
            rows = read_jsonl(events)
            lines = {r["PA"] for r in rows
                     if r.get("Event") in ("cache_hit", "cache_miss")
                     and int(r["pc"], 0) // 64 == target // 64}
            if len(lines) != 1:
                print("Cache: no unique control line", lines, flush=True)
                return False, False
            extra = dict(extra, TARGET_PAS=lines.pop())
        cmd.extend(["--model", model, "--pc", hex(address),
                    "--params", json.dumps(extra)])
    elif unit == "off" or phase == "baseline":
        model_expected = None
    if phase == "inject":
        cmd.append("--inject")
    with log.open("wb") as stream:
        proc = sp.Popen(cmd, stdout=stream, stderr=sp.STDOUT,
                        start_new_session=True)
        try:
            code = proc.wait(timeout=60)
        except sp.TimeoutExpired:
            os.killpg(proc.pid, 9)
            proc.wait()
            code = 124
    text = log.read_text(errors="replace")
    traces = [p for p in out.glob("*")
              if p.suffix in (".jsonl", ".csv", ".log")]
    hit = bool(marker and any(marker in p.read_text(errors="replace")
                              for p in traces))
    completed = code == 0 and "SE_DONE" in text and "MIDTERM_EXIT" in text
    verify, info = validate_run_evidence(
        out, unit, "masked" if expect_masked else phase, ordinal,
        model_expected,
        control_dir=(root / "IDU-control") if unit == "IDU" else None)
    if unit == "mmu-final":
        events = out / "prop_evt.txt.gz"
        if events.exists():
            try:
                with gzip.open(events, "rt") as stream:
                    hit = any(marker in line for line in stream)
            except (OSError, EOFError, UnicodeDecodeError):
                hit = False
        expected = "34" if phase == "inject" and not expect_masked else "0"
        probe_ok = code == 0 and any(
            l.startswith("MMU_PROBE " + phase + " ") and "m5" in l
            and l.endswith(" " + expected) for l in text.splitlines())
        completed = probe_ok and verify
    else:
        completed = completed and verify
    if info:
        (out / "audit.json").write_text(
            json.dumps(info, indent=2, default=str) + "\n")
    if not verify:
        print(name, "evidence verification failed:",
              info.get("status", FAIL), info.get("errors", []), flush=True)
    print(name, "exit", code, "completed", completed, "marker", hit,
          "verified", verify, flush=True)
    return completed, hit


def main(argv=None):
    global root, elf, mmu, target, words, cases
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--units", nargs="+", choices=UNITS[1:],
                        default=UNITS[1:])
    parser.add_argument("--special", action="store_true",
                        help="also run explicit IDU/M08 ordinal-1 masked cases")
    args = parser.parse_args(argv)
    root = args.directory.resolve()
    root.mkdir(parents=True, exist_ok=False)
    elf = root / "probe"
    sp.run(["gcc", "-nostdlib", "-static", "-o", elf, HERE / "probe.S"],
           check=True)
    symbols = sp.check_output(["nm", "-n", elf], text=True)
    (root / "symbols.txt").write_text(symbols)
    pc = {fields[2]: int(fields[0], 16) for line in symbols.splitlines()
          if len(fields := line.split()) == 3}
    target = pc["landing"]
    mmu = root / "mmu.elf"
    if "mmu-final" in args.units:
        sp.run(["gcc", "-nostdlib", "-static",
                "-Wl,-Ttext=0x80010000,--build-id=none",
                "-o", mmu, HERE / "mmu.S"], check=True)
        mmu_symbols = sp.check_output(["nm", "-n", mmu], text=True)
        (root / "mmu-symbols.txt").write_text(mmu_symbols)
        words = next(int(l.split()[0], 16) for l in mmu_symbols.splitlines()
                     if l.endswith(" words"))
    else:
        words = 0
    cases = {
        "BPU": ("M002", pc["load"] + 8, {}, '"applied":true'),
        "Cache": ("M001", target, {"BYTE_OFFSET": target % 64,
                                   "TARGET_VAS": hex(target)}, '"m001_inject"'),
        "Dispatch": ("M003", target, {}, "FAULT_APPLIED_IQ_FALSE_FULL"),
        "FPU": ("M001", pc["fp"], {}, '"fault_inject"'),
        "IDU": ("M001", target, {}, '"inject"'),
        "IEX": ("M001", target, {}, '"inject"'),
        "IFU": ("M001", target, {"VICTIM_PC": target + 4}, '"inject"'),
        "ISU": ("M003", pc["load"], {}, '"fault_inject"'),
        "RF_WB": ("M001", target, {"PRODUCER_PC": pc["producer"]}, "M001_INJECT"),
        "RNU": ("M001", target, {}, "M001_INJECT_SWAP"),
        "ROB": ("M001", target, {}, "inject_m001"),
        "lsu": ("CHAOSLSQFwd", 0, {"byteOffset": 0, "faultMask": 1},
                "Site: store->load_forward, FaultType: bit_flip"),
        "mmu-final": ("M08", words, {"mmuTargetMode": "Read",
                                     "mmuM08PaXorMask": 8},
                      "mmu_fault_activate"),
    }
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
    if args.special:
        if "IDU" in args.units and run(
                "IDU", "inject", ordinal=1, name="IDU-ord1-masked",
                expect_masked=True) != (True, True):
            missed.append("IDU-ord1-masked")
        if "mmu-final" in args.units and run(
                "mmu-final", "inject", ordinal=1,
                name="mmu-final-ord1-masked",
                expect_masked=True) != (True, True):
            missed.append("mmu-final-ord1-masked")
    if missed:
        sys.exit("Evidence validation failed for " + ", ".join(missed))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
