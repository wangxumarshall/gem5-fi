#!/usr/bin/env python3
"""IDU 5-model / 5-context / 3-timing experiment runner.

Phases:
  preflight : fault-off golden + count-only for all 25 (Model, Context) pairs
  pilot     : one Fault + Control pilot per model (C01, T02)
  formal    : 75 Fault (M x C x T) + 25 paired Control runs

Every run gets its own outdir with:
  stdout.txt / stderr.txt  raw gem5 output
  trace.jsonl              CHAOSIDUFI causal trace (when enabled)
  meta.json                command, exit code, hashes, parsed oracle, terminal state

The runner never fabricates a result: missing events / parse failures are
recorded explicitly as TRACE_INCOMPLETE / NO_ELIGIBLE_EVENT.
"""

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(os.environ.get("IDU_ROOT",
                            Path(__file__).resolve().parent.parent))
GEM5 = ROOT / "gem5" / "build" / "ARM" / "gem5.opt"
SE_CONFIG = ROOT / "configs" / "se" / "idu_5x3.py"
FS_CONFIG = ROOT / "gem5" / "configs" / "example" / "arm" / "idu_m005_fs.py"
if not FS_CONFIG.exists():
    FS_CONFIG = ROOT / "configs" / "fs" / "idu_m005_fs.py"
WORKLOADS = ROOT / "workloads" / "build"

MODELS = ["M001", "M002", "M003", "M004", "M005"]
CONTEXTS = ["C01", "C02", "C03", "C04", "C05"]

# Frozen target PCs, verified by objdump of the built ELFs (see Source_Audit.md).
# M001-M004: SE, single binary per model, context selected by argv[1].
# M005: ARM FS bare-metal, one ELF per context.
TARGETS = {
    "M001": {
        "platform": "SE",
        "binary": WORKLOADS / "idu_add_leaf",
        "pcs": {"C01": 0x40015C, "C02": 0x40018C, "C03": 0x4001B8,
                "C04": 0x4001EC, "C05": 0x40022C},
        "golden_result": {"C01": 0x9B, "C02": 0x50028, "C03": 0x9B,
                          "C04": 0x9B, "C05": 0x9B},
        "fault_result": {"C01": 0x91, "C02": 0x50026, "C03": 0x9B,
                         "C04": 0x91, "C05": 0x91},
    },
    "M002": {
        "platform": "SE",
        "binary": WORKLOADS / "idu_src_desc",
        "pcs": {"C01": 0x400160, "C02": 0x400194, "C03": 0x4001C4,
                "C04": 0x4001FC, "C05": 0x40023C},
        "golden_result": {"C01": 0x69, "C02": 0xCD, "C03": 0x69,
                          "C04": 0x13B, "C05": 0x13B},
        "fault_result": {"C01": 0x7B, "C02": 0xF0, "C03": 0x69,
                         "C04": 0x11A, "C05": 0x14B},
    },
    "M003": {
        "platform": "SE",
        "binary": WORKLOADS / "idu_ldp_wb",
        "pcs": {"C01": 0x400160, "C02": 0x400190, "C03": 0x4001C0,
                "C04": 0x4001F4, "C05": 0x400238},
        "golden_result": {"C01": 0x50, "C02": 0xA0, "C03": 0x0,
                          "C04": 0x285, "C05": 0xFFFFFFFFFFFFFF60},
        "fault_result": {"C01": 0x58, "C02": 0xA8, "C03": 0x0,
                         "C04": 0x295, "C05": 0xFFFFFFFFFFFFFF68},
    },
    "M004": {
        "platform": "SE",
        "binary": WORKLOADS / "idu_serialize",
        "pcs": {"C01": 0x400180, "C02": 0x4001DC, "C03": 0x400228,
                "C04": 0x400284, "C05": 0x4002E0},
        "golden_result": {"C01": 0xB9, "C02": 0xE6, "C03": 0x1D6,
                          "C04": 0x145, "C05": 0x271},
        # Serialization-only: data result must be identical to golden.
        "fault_result": {"C01": 0xB9, "C02": 0xE6, "C03": 0x1D6,
                         "C04": 0x145, "C05": 0x271},
    },
    "M005": {
        "platform": "FS",
        "binary": {c: WORKLOADS / f"idu_false_unknown_{c}" for c in CONTEXTS},
        "pcs": {"C01": 0x800017E0, "C02": 0x800017F4, "C03": 0x800017F0,
                "C04": 0x800017F4, "C05": 0x800017EC},
    },
}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run_dir(phase, model, context, timing=None, role=None):
    base = ROOT / phase / model / context
    if timing:
        base = base / timing
    if role:
        base = base / role
    return base


def build_cmd(model, run_model, context, timing, ordinal, mutation,
              trace_file, outdir):
    tgt = TARGETS[model]
    pc = tgt["pcs"][context]
    if tgt["platform"] == "SE":
        cmd = [
            str(GEM5), f"--outdir={outdir}", str(SE_CONFIG),
            f"--cmd={tgt['binary']}", f"--args={context}",
            "--model=" + run_model,
            "--sample-run-id=" + f"{model}-{context}-{timing or 'COUNT'}",
            f"--context={context}", f"--timing={timing or 'COUNT'}",
            "--target-ordinal=" + str(ordinal),
            "--target-pc=" + hex(pc),
        ]
        if mutation:
            cmd.append("--mutation")
        if trace_file:
            cmd.append("--trace-file=" + str(trace_file))
        return cmd
    # FS (M005)
    cmd = [
        str(GEM5), f"--outdir={outdir}", str(FS_CONFIG),
        f"--kernel={tgt['binary'][context]}", "--cpu=o3", "--mem-size=512MB",
        "--exit-on-uart-eot",
        "--model=" + run_model,
        "--sample-run-id=" + f"{model}-{context}-{timing or 'COUNT'}",
        f"--context={context}", f"--timing={timing or 'COUNT'}",
        "--target_ordinal=" + str(ordinal),
        "--target_pc=" + hex(pc),
    ]
    if mutation:
        cmd.append("--mutation")
    if trace_file:
        cmd.append("--trace_file=" + str(trace_file))
    return cmd


RESULT_RE = re.compile(r"RESULT=0x([0-9a-fA-F]+)")
M005_RE = {
    "handler_count": re.compile(r"handler_count=(\d+)"),
    "continuation_count": re.compile(r"continuation_count=(\d+)"),
    "esr": re.compile(r"esr=(\d+)"),
    "elr": re.compile(r"elr=(\d+)"),
    "spsr": re.compile(r"spsr=(\d+)"),
}


def parse_stdout(model, text):
    out = {}
    if model == "M005":
        for k, rx in M005_RE.items():
            m = rx.search(text)
            if m:
                out[k] = int(m.group(1))
        out["has_end"] = "IDU_M005_END" in text
    else:
        m = RESULT_RE.search(text)
        if m:
            out["result"] = int(m.group(1), 16)
    return out


def read_trace(path):
    events = []
    if not path or not Path(path).exists():
        return events
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                events.append({"type": "TRACE_PARSE_ERROR", "raw": line})
    return events


def summarize_trace(events):
    eligible = [e for e in events if e.get("type") == "eligible"]
    qualified = [e for e in events if e.get("type") == "eligible_qualified"]
    retired = [e for e in events if e.get("type") == "eligible_retired"]
    pub = [e for e in events if e.get("type") == "decode_publish"
           and e.get("eligible") is True]
    inj = [e for e in events if e.get("type") == "inject"]
    out = {
        "n_events": len(events),
        "n_eligible": len(eligible),
        "eligible_ordinals": [e.get("ordinal") for e in eligible],
        "eligible_pcs": [hex(e.get("pc", 0)) for e in eligible],
        "n_qualified": len(qualified),
        "qualified": [
            {"eligible_ordinal": e.get("eligible_ordinal"),
             "seq": e.get("seq"), "pc": hex(e.get("pc", 0)),
             "event_id": e.get("event_id")}
            for e in qualified
        ],
        "n_retired_eligible": len(retired),
        "retired_eligible": [
            {"eligible_ordinal": e.get("eligible_ordinal"),
             "seq": e.get("seq"), "pc": hex(e.get("pc", 0)),
             "event_id": e.get("event_id")}
            for e in retired
        ],
        "n_publish_eligible": len(pub),
        "publish_eligible": [
            {"eligible_ordinal": e.get("ordinal"),
             "seq": e.get("seq"), "pc": hex(e.get("pc", 0)),
             "older_rob_entries": e.get("older_rob_entries"),
             "event_id": e.get("event_id")}
            for e in pub
        ],
        "n_inject": len(inj),
        "inject": inj,
        "event_types": {},
    }
    for e in events:
        out["event_types"][e.get("type")] = out["event_types"].get(e.get("type"), 0) + 1
    return out



def _types(events):
    out = {}
    for e in events:
        out[e.get("type")] = out.get(e.get("type"), 0) + 1
    return out


def classify_fault(model, ctx, fmeta, fevs, cmeta, cevs, outdir):
    """Terminal classification per Excel sheet 8.终态分类.

    Only evidence present in the raw trace/output is used; absent causal
    edges yield TRACE_INCOMPLETE, never an inferred SDC/Masked.
    """
    ev = _types(fevs)
    cerr = (Path(outdir) / "stderr.txt").read_text(errors="replace")
    if fmeta.get("timed_out"):
        return "HANG/TIMEOUT", {"reason": "runner timeout"}
    if fmeta.get("exit_code") != 0 or "panic:" in cerr:
        return "SIMULATOR_ERROR", {"exit_code": fmeta.get("exit_code")}
    if ev.get("TRACE_PARSE_ERROR"):
        return "TRACE_INCOMPLETE", {"reason": "invalid JSONL line"}
    n_elig = fmeta["trace_summary"]["n_eligible"]
    n_inj = ev.get("inject", 0)
    if n_inj == 0:
        return ("NO_ELIGIBLE_EVENT" if n_elig == 0
                else "INJECTION_NOT_ACTIVATED"), {"n_eligible": n_elig}
    if n_inj != 1:
        return "TRACE_INCOMPLETE", {"reason": "injection count != 1",
                                    "n_inject": n_inj}
    squashed = ev.get("squash", 0) > 0
    retired = ev.get("retire", 0) > 0
    consumers = ev.get("consumer_rename", 0)
    overwrite = ev.get("overwrite_waw", 0)
    cfault = ev.get("commit_fault", 0)
    trap = ev.get("trap_taken", 0)

    if model == "M005":
        hc = fmeta["parsed"].get("handler_count")
        cc = fmeta["parsed"].get("continuation_count")
        if hc is not None and hc >= 1 and cc == 3 and cfault and trap:
            return "DETECTED_CONTAINED", {
                "handler_count": hc, "continuation_count": cc,
                "esr": fmeta["parsed"].get("esr"),
                "elr": fmeta["parsed"].get("elr")}
        if not hc and squashed:
            return "SQUASHED", {"handler_count": hc}
        if not hc:
            return "INJECTION_NOT_ACTIVATED", {"handler_count": hc}
        return "TRACE_INCOMPLETE", {"handler_count": hc}

    if model == "M004":
        enter = [e for e in fevs if e.get("type") ==
                 "rename_serialize_enter"]
        exit_ = [e for e in fevs if e.get("type") ==
                 "rename_serialize_exit"]
        older_enter = enter[0].get("older_rob_entries") if enter else None
        stall = bool(enter and exit_)
        rf = fmeta["parsed"].get("result")
        rc = cmeta["parsed"].get("result")
        if retired and stall and older_enter is not None and older_enter > 0:
            return ("SERIALIZATION_DELAY_ONLY" if rf == rc else "SDC"), {
                "fault_result": rf, "control_result": rc,
                "older_rob_at_stall_enter": older_enter,
                "stall_duration_ticks":
                    exit_[0].get("stall_duration_ticks")}
        if retired and stall:
            return "TRACE_INCOMPLETE", {
                "reason": "stall entered but no older ROB state observed",
                "older_rob_at_stall_enter": older_enter}
        if squashed and not retired:
            return "SQUASHED", {}
        return "TRACE_INCOMPLETE", {"stall": stall,
                                    "retired": retired,
                                    "older_rob_at_stall_enter": older_enter}

    # M001/M002/M003 data models
    rf = fmeta["parsed"].get("result")
    rc = cmeta["parsed"].get("result")
    if squashed and not retired:
        return "SQUASHED", {"fault_result": rf}
    if not retired:
        return "TRACE_INCOMPLETE", {"reason": "target never retired"}
    if rf != rc:
        if consumers:
            return "SDC", {"fault_result": rf, "control_result": rc,
                           "consumers": consumers}
        return "TRACE_INCOMPLETE", {"reason": "oracle differs without a "
                                    "traced consumer edge",
                                    "fault_result": rf,
                                    "control_result": rc}
    # Software output identical.
    if overwrite:
        return "ACTIVATED_MASKED", {"fault_result": rf,
                                    "control_result": rc,
                                    "overwrite_events": overwrite}
    if consumers:
        return "TRACE_INCOMPLETE", {"reason": "consumer read faulty value "
                                    "but output matches without overwrite "
                                    "evidence"}
    return "ARCH_STATE_CORRUPTION", {"fault_result": rf,
                                     "control_result": rc}


def run_one(phase, model, context, timing=None, role=None, ordinal=0,
            mutation=False, timeout=1800, golden_model=None):
    """Execute a single gem5 run and persist raw evidence."""
    outdir = run_dir(phase, model, context, timing, role)
    outdir.mkdir(parents=True, exist_ok=True)
    trace = outdir / "trace.jsonl"
    if trace.exists():
        trace.unlink()

    run_model = golden_model if golden_model is not None else model
    cmd = build_cmd(model, run_model, context, timing, ordinal, mutation,
                    trace if run_model != "NONE" else None, outdir)
    stdout_p = outdir / "stdout.txt"
    stderr_p = outdir / "stderr.txt"
    t0 = time.time()
    timed_out = False
    with open(stdout_p, "w") as so, open(stderr_p, "w") as se:
        try:
            proc = subprocess.run(cmd, stdout=so, stderr=se,
                                  timeout=timeout, cwd=str(ROOT))
            rc = proc.returncode
        except subprocess.TimeoutExpired:
            rc = -9
            timed_out = True
    elapsed = time.time() - t0

    text = stdout_p.read_text(errors="replace")
    # Full-system UART output is written to outdir/stdout (terminal dump).
    term_text = ""
    for cand in ("stdout", "stdio_terminal", "terminal"):
        tp = outdir / cand
        if tp.exists():
            term_text += tp.read_text(errors="replace") + "\n"
    parsed = parse_stdout(model, text + "\n" + term_text)
    events = read_trace(trace)
    summary = summarize_trace(events)

    meta = {
        "phase": phase,
        "model": model,
        "run_model": run_model,
        "context": context,
        "timing": timing,
        "role": role,
        "ordinal": ordinal,
        "mutation": mutation,
        "platform": TARGETS[model]["platform"],
        "binary": (str(TARGETS[model]["binary"])
                   if TARGETS[model]["platform"] == "SE"
                   else str(TARGETS[model]["binary"][context])),
        "binary_sha256": sha256(TARGETS[model]["binary"]
                                if TARGETS[model]["platform"] == "SE"
                                else TARGETS[model]["binary"][context]),
        "target_pc": TARGETS[model]["pcs"][context],
        "cmd": cmd,
        "exit_code": rc,
        "timed_out": timed_out,
        "elapsed_s": round(elapsed, 2),
        "parsed": parsed,
        "trace_summary": summary,
        "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    (outdir / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    return meta


def ordinals(n):
    if n <= 0:
        return None
    return {
        "T01": math.ceil(0.1 * n),
        "T02": math.ceil(0.5 * n),
        "T03": math.ceil(0.9 * n),
    }


def cmd_preflight(args):
    results = {}
    for model in _csv(args.models, MODELS):
        results[model] = {}
        for ctx in _csv(args.contexts, CONTEXTS):
            pair = f"{model}/{ctx}"
            print(f"[preflight] golden {pair}", flush=True)
            golden = run_one("golden", model, ctx, role=None, ordinal=0,
                             mutation=False, golden_model="NONE",
                             timeout=args.timeout)
            print(f"[preflight] count-only {pair}", flush=True)
            count = run_one("preflight", model, ctx, role=None, ordinal=0,
                            mutation=False, timeout=args.timeout)
            n_dec = count["trace_summary"]["n_eligible"]
            # Qualified = the dynamic instance actually reached COMMIT
            # (eligible_retired). Speculative instances that reach Rename but
            # are later squashed do not count toward N.
            if model == "M004":
                # Frozen M004 eligible event: Decode->Rename publish with a
                # real older DynInst in the ROB (not "must already retire").
                qs = count["trace_summary"]["publish_eligible"]
                dec_ord = [q["eligible_ordinal"] for q in qs]
            else:
                qs = count["trace_summary"]["retired_eligible"]
                dec_ord = [q["eligible_ordinal"] for q in qs]
            n = len(dec_ord)
            pos = ordinals(n)
            decode_ords = None
            distinct = False
            if pos is not None:
                decode_ords = {k: dec_ord[v - 1] for k, v in pos.items()}
                distinct = len(set(decode_ords.values())) == len(decode_ords)
            results[model][ctx] = {
                "golden": golden["parsed"],
                "count_only": count["parsed"],
                "n_eligible_decode_events": n_dec,
                "n_qualified": n,
                "n_qualified_at_rename": count["trace_summary"]["n_qualified"],
                "n_publish_eligible":
                    count["trace_summary"]["n_publish_eligible"],
                "qualified_decode_ordinals": dec_ord,
                "ordinal_positions": pos,
                "ordinals": decode_ords,
                "ordinals_distinct": distinct,
                "status": ("PASS" if (n >= 3 and distinct) else "BLOCKED"),
                "golden_exit": golden["exit_code"],
                "count_exit": count["exit_code"],
            }
            print(f"  Ndecode={n_dec} Nqual={n} decode_ordinals={decode_ords}"
                  f" -> {results[model][ctx]['status']}", flush=True)
    out = ROOT / "reports" / "preflight_results.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2) + "\n")
    print(f"wrote {out}")
    return 0


def cmd_pilot(args):
    summary = []
    contexts = _csv(args.contexts, ["C01"])
    for model in _csv(args.models, MODELS):
        ctx = contexts[0]
        pre = json.loads((ROOT / "reports" / "preflight_results.json").read_text())
        ords = pre[model][ctx]["ordinals"]
        if not ords:
            print(f"[pilot] {model}: no ordinals; BLOCKED")
            summary.append({"model": model, "status": "BLOCKED"})
            continue
        print(f"[pilot] {model} fault {ctx}/T02 ordinal={ords['T02']}", flush=True)
        f = run_one("pilots", model, ctx, "T02", "fault",
                    ordinal=ords["T02"], mutation=True, timeout=args.timeout)
        print(f"[pilot] {model} control {ctx}", flush=True)
        c = run_one("pilots", model, ctx, "T02", "control",
                    ordinal=ords["T02"], mutation=False, timeout=args.timeout)
        summary.append({"model": model, "fault": f, "control": c})
    out = ROOT / "pilots" / "pilot_summary.json"
    out.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"wrote {out}")
    return 0


def cmd_formal(args):
    pre = json.loads((ROOT / "reports" / "preflight_results.json").read_text())
    index = []
    timings = _csv(args.timings, ["T01", "T02", "T03"])
    for model in _csv(args.models, MODELS):
        for ctx in _csv(args.contexts, CONTEXTS):
            entry = pre[model][ctx]
            if entry["status"] != "PASS":
                index.append({"model": model, "context": ctx,
                              "status": entry["status"],
                              "reason": "preflight not PASS"})
                continue
            # paired control: one per (M,C), run once, identical to count-only
            print(f"[formal] control {model}/{ctx}", flush=True)
            c = run_one("experiments", model, ctx, None, "control",
                        ordinal=0, mutation=False, timeout=args.timeout)
            for timing in timings:
                ordinal = entry["ordinals"][timing]
                print(f"[formal] fault {model}/{ctx}/{timing} ord={ordinal}",
                      flush=True)
                f = run_one("experiments", model, ctx, timing, "fault",
                            ordinal=ordinal, mutation=True,
                            timeout=args.timeout)
                fdir = run_dir("experiments", model, ctx, timing, "fault")
                fevs = read_trace(fdir / "trace.jsonl")
                cevs = read_trace(run_dir("experiments", model, ctx, None,
                                          "control") / "trace.jsonl")
                terminal, tevidence = classify_fault(
                    model, ctx, f, fevs, c, cevs, fdir)
                (fdir / "terminal.json").write_text(json.dumps(
                    {"terminal": terminal, "evidence": tevidence}, indent=2)
                    + "\n")
                expected_f = TARGETS[model].get("fault_result", {}).get(ctx)
                expected_g = TARGETS[model].get("golden_result", {}).get(ctx)
                index.append({
                    "model": model, "context": ctx, "timing": timing,
                    "ordinal": ordinal,
                    "fault_dir": str(fdir),
                    "fault_exit": f["exit_code"],
                    "fault_parsed": f["parsed"],
                    "fault_n_eligible": f["trace_summary"]["n_eligible"],
                    "fault_n_qualified": f["trace_summary"]["n_qualified"],
                    "fault_n_retired_eligible":
                        f["trace_summary"]["n_retired_eligible"],
                    "fault_n_inject": f["trace_summary"]["n_inject"],
                    "control_dir": str(run_dir("experiments", model, ctx,
                                               None, "control")),
                    "control_exit": c["exit_code"],
                    "control_parsed": c["parsed"],
                    "control_n_eligible": c["trace_summary"]["n_eligible"],
                    "control_n_qualified": c["trace_summary"]["n_qualified"],
                    "control_n_retired_eligible":
                        c["trace_summary"]["n_retired_eligible"],
                    "control_n_inject": c["trace_summary"]["n_inject"],
                    "expected_golden_result": expected_g,
                    "expected_fault_result": expected_f,
                    "oracle_matches_expected": (
                        f["parsed"].get("result") == expected_f
                        if expected_f is not None else None),
                    "terminal": terminal,
                    "terminal_evidence": tevidence,
                    "status": "RUN",
                })
    out = ROOT / "reports" / "formal_index.json"
    out.write_text(json.dumps(index, indent=2) + "\n")
    print(f"wrote {out}")
    return 0


def _csv(v, default):
    if not v:
        return list(default)
    return [x.strip() for x in v.split(",") if x.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("phase", choices=["preflight", "pilot", "formal"])
    ap.add_argument("--timeout", type=int, default=1800)
    ap.add_argument("--models", default="", help="comma list, e.g. M001,M003")
    ap.add_argument("--contexts", default="", help="comma list, e.g. C01,C05")
    ap.add_argument("--timings", default="", help="comma list, e.g. T02")
    args = ap.parse_args()
    if not GEM5.exists():
        sys.exit(f"missing gem5 binary: {GEM5}")
    return {"preflight": cmd_preflight, "pilot": cmd_pilot,
            "formal": cmd_formal}[args.phase](args)


if __name__ == "__main__":
    sys.exit(main())
