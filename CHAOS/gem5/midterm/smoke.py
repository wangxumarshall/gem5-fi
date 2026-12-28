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

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("directory", type=Path)
parser.add_argument("--units", nargs="+", choices=UNITS[1:], default=UNITS[1:])
parser.add_argument("--special", action="store_true",
                    help="also run explicit IDU/M08 ordinal-1 masked cases")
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


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text().splitlines()
            if line.strip()]


def idu_ordinal_from_control(path):
    for row in read_jsonl(path):
        if row.get("type") == "eligible_retired" and row.get("retired"):
            return int(row["eligible_ordinal"]), int(row["seq"]), row.get("dst0_value")
    raise RuntimeError("IDU control trace has no retired eligible instance")


def validate_idu(control_path, inject_path, ordinal, masked=False):
    ctrl, inj = read_jsonl(control_path), read_jsonl(inject_path)
    injects = [r for r in inj if r.get("type") == "inject"]
    if len(injects) != 1:
        return False, {"error": "inject events=" + str(len(injects))}
    ev = injects[0]
    elig = next((r for r in inj if r.get("event_id") == ev.get("parent_event_id")
                 and r.get("type") == "eligible"), {})
    info = {"ordinal": elig.get("ordinal"), "inject_event": ev.get("event_id")}
    if info["ordinal"] != ordinal:
        return False, dict(info, error="ordinal mismatch")
    built = [r for r in inj if r.get("type") == "inst_built"
             and r.get("parent_event_id") == ev.get("event_id")]
    if len(built) != 1:
        return False, dict(info, error="missing inst_built")
    seq = int(built[0]["seq"])
    info["seq"] = seq
    retired = [r for r in inj if r.get("type") == "eligible_retired"
               and r.get("seq") == seq and r.get("retired")]
    qualified = [r for r in inj if r.get("type") == "eligible_qualified"
                 and r.get("seq") == seq]
    target_ret = [r for r in inj if r.get("type") == "retire"
                  and r.get("seq") == seq and r.get("is_target")]
    ctrl_ret = [r for r in ctrl if r.get("type") == "eligible_retired"
                and r.get("eligible_ordinal") == ordinal and r.get("retired")]
    ctrl_elig = [r for r in ctrl if r.get("type") == "eligible"
                 and r.get("ordinal") == ordinal]
    ctrl_built = [r for r in ctrl if r.get("type") == "eligible_built"
                  and ctrl_elig and r.get("parent_event_id") == ctrl_elig[0].get("event_id")]
    info.update(eligible_retired=len(retired), qualified=len(qualified),
                target_retire=len(target_ret), control_retired=len(ctrl_ret),
                control_eligible=len(ctrl_elig), control_built=len(ctrl_built))
    if masked:
        ok = (not retired and not qualified and not target_ret
              and len(ctrl_elig) == 1 and len(ctrl_built) == 1
              and len(ctrl_ret) == 0)
        info["masked"] = ok
        return ok, info
    if not (retired and qualified and target_ret and len(ctrl_ret) == 1):
        return False, info
    cval, ival = ctrl_ret[0].get("dst0_value"), target_ret[0].get("dst0_value")
    info.update(control_dst0=cval, inject_dst0=ival,
                normal_leaf=ev.get("decoded_leaf"), actual_leaf=ev.get("actual_leaf"))
    if cval is None or ival is None or cval == ival:
        return False, dict(info, error="retired value not distinguished")
    consumers = [r for r in inj if r.get("type") == "consumer_rename"
                 and r.get("seq", 0) > seq]
    info["consumer_events"] = len(consumers)
    return bool(consumers), info


def read_prop_events(path):
    rows = []
    with gzip.open(path, "rt") as stream:
        for line in stream:
            if not line.startswith("PROP-EVT:"):
                continue
            row = {}
            for token in shlex.split(line[len("PROP-EVT:"):]):
                if "=" in token:
                    k, v = token.split("=", 1)
                    row[k] = v
            rows.append(row)
    return rows


def same_addr(a, b):
    try:
        return int(str(a), 16) == int(str(b), 16)
    except ValueError:
        return False


def validate_mmu(out, inject, ordinal):
    path = out / "prop_evt.txt.gz"
    if not path.exists():
        return not inject, {"error": "missing prop_evt.txt.gz"}
    rows = read_prop_events(path)
    by_id = {int(r["event_id"]): r for r in rows
             if r.get("event_id", "").isdigit()}
    acts = [r for r in rows if r.get("kind") == "mmu_fault_activate"]
    sums = [r for r in rows if r.get("kind") == "mmu_fault_summary"]
    if not inject:
        return not acts and not sums, {"activations": len(acts),
                                       "summaries": len(sums)}
    if len(acts) != 1 or len(sums) != 1:
        return False, {"error": "activation/summary count",
                       "activations": len(acts), "summaries": len(sums)}
    act, s = acts[0], sums[0]
    bad_pa = act.get("pa", "")
    info = {k: s.get(k) for k in (
        "outcome", "state_consumed", "result_consumed", "result_propagated",
        "architectural_commit", "consumer_count", "masked_reason",
        "corrupted_result_event_id", "clean_retry_event_id",
        "result_consumed_event_id")}
    info.update(activation_event=act.get("event_id"),
                summary_event=s.get("event_id"), activation_pa=bad_pa)
    cr = by_id.get(int(s.get("corrupted_result_event_id", "0") or 0), {})
    info.update(corrupted_result_pa=cr.get("pa"),
                corrupted_result_flag=cr.get("result_corrupted"))
    if ordinal == 1:
        rr = by_id.get(int(s.get("clean_retry_event_id", "0") or 0), {})
        info.update(clean_retry_pa=rr.get("pa"))
        ok = (s.get("outcome") == "activated_not_consumed" and
              s.get("state_consumed") == "0" and
              s.get("result_consumed") == "0" and
              s.get("result_propagated") == "0" and
              s.get("architectural_commit") == "0" and
              s.get("consumer_count") == "0" and
              s.get("clean_retry_event_id") not in (None, "", "0") and
              cr.get("result_corrupted") == "1" and
              same_addr(cr.get("pa"), bad_pa) and
              rr.get("result_corrupted") == "0" and
              not same_addr(rr.get("pa"), bad_pa) and
              s.get("masked_reason") == "clean_retry_overwrote_fault_result")
        info["masked_by_clean_retry"] = ok
        return ok, info
    ce = by_id.get(int(s.get("result_consumed_event_id", "0") or 0), {})
    cm = by_id.get(int(s.get("architectural_commit_event_id", "0") or 0), {})
    info.update(consumed_event_kind=ce.get("kind"),
                consumed_event_pa=ce.get("pa"),
                commit_event_kind=cm.get("kind"),
                commit_event_result_consumed=cm.get("result_consumed"))
    ok = (s.get("outcome") == "activated_consumed" and
          s.get("state_consumed") == "0" and
          s.get("result_consumed") == "1" and
          s.get("result_propagated") == "1" and
          s.get("architectural_commit") == "1" and
          int(s.get("consumer_count", "0") or 0) >= 1 and
          s.get("clean_retry_event_id") in (None, "", "0") and
          cr.get("result_corrupted") == "1" and
          same_addr(cr.get("pa"), bad_pa) and
          ce.get("kind") == "memory_response" and
          ce.get("result_consumed") == "1" and
          same_addr(ce.get("pa"), bad_pa) and
          cm.get("kind") == "commit" and
          cm.get("result_consumed") == "1" and
          s.get("masked_reason") == "consumed")
    info["consumed_verified"] = ok
    return ok, info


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
    if unit != "off" and phase != "baseline":
        model, address, extra, marker = cases[unit]
        if phase == "inject":
            if unit == "mmu-final" and ordinal is None:
                # The first translation is retried. The second supplies the
                # address actually consumed by this load on the frozen board.
                ordinal = 2
            elif unit == "IDU" and ordinal is None:
                ordinal, seq, value = idu_ordinal_from_control(
                    root / "IDU-control/events.jsonl")
                print("IDU calibrated ordinal", ordinal, "seq", seq,
                      "control_dst0", value, flush=True)
        if ordinal is not None:
            cmd.extend(["--ordinal", str(ordinal)])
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
    verify, info = True, {}
    if unit == "IDU" and phase == "inject":
        verify, info = validate_idu(root / "IDU-control/events.jsonl",
                                    out / "events.jsonl", ordinal, expect_masked)
    if unit == "mmu-final":
        events = out / "prop_evt.txt.gz"
        if events.exists():
            with gzip.open(events, "rt") as stream:
                hit = any(marker in line for line in stream)
        expected = "34" if phase == "inject" and not expect_masked else "0"
        probe_ok = code == 0 and any(
            l.startswith("MMU_PROBE " + phase + " ") and "m5" in l
            and l.endswith(" " + expected) for l in text.splitlines())
        verify, info = validate_mmu(out, phase == "inject",
                                    ordinal if ordinal is not None else 2)
        completed = probe_ok and verify
    elif not verify:
        completed = False
    if info:
        (out / "audit.json").write_text(json.dumps(info, indent=2) + "\n")
    if not verify:
        print(name, "evidence verification failed:", info, flush=True)
    print(name, "exit", code, "completed", completed, "marker", hit,
          "verified", verify, flush=True)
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
if args.special:
    if "IDU" in args.units and run(
            "IDU", "inject", ordinal=1, name="IDU-ord1-masked",
            expect_masked=True) != (True, True):
        missed.append("IDU-ord1-masked")
    if "mmu-final" in args.units and run(
            "mmu-final", "inject", ordinal=1, name="mmu-final-ord1-masked",
            expect_masked=True) != (True, True):
        missed.append("mmu-final-ord1-masked")
if missed:
    sys.exit("Check traces manually for " + ", ".join(missed))
