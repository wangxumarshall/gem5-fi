#!/usr/bin/env python3
# driver.py — ROB experiment batch driver.
#
# Per (model, context):
#   control: count_only=True (no injection) + ctrace -> golden RESULT + N.
#   fault T01/T02/T03: inject on ceil(10/50/90% * N)-th eligible event
#   (eventsToSkip = K-1). N read from the control run.
#
# Evidence layout:
#   evidence/<model>/<context>/<role>/  (role = control|fault_T01|...)
#     sim_stdout.log  sim_stderr.log  rob_fault_events.csv  commit_trace.csv.gz ...
import argparse, math, os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEM5 = os.path.join(ROOT, "gem5", "build", "ARM", "gem5.opt")
CFG = os.path.join(ROOT, "gem5", "configs", "se", "rob_proxy.py")
WLD = os.path.join(ROOT, "workloads", "rob")
EV = os.path.join(ROOT, "evidence")
SYM = os.path.join(WLD, "symbols.tsv")
RESULTS = os.path.join(ROOT, "evidence", "results.csv")

CONTEXTS = ["C01", "C02", "C03", "C04", "C05"]

def load_symbols():
    d = {}
    with open(SYM) as f:
        next(f)
        for line in f:
            w, sym, addr = line.split()
            model, ctx = w.split("_", 1)
            d.setdefault((model, ctx), {})[sym] = int(addr, 16)
    return d

def build_args(model, ctx, syms, outdir, count_only=False, kskip=0):
    wl = f"{model}_{ctx}"
    args = [GEM5, f"--outdir={outdir}", CFG, "--cmd", os.path.join(WLD, wl),
            "--model", model, "--ctrace"]
    target = next((a for s, a in syms.items()
                   if s.startswith("target_m") and not s.endswith("_child")),
                  None)
    if target is not None:
        args += ["--target_pc", hex(target)]
    if model == "m004":
        alt = next((a for s, a in syms.items() if s.startswith("alt_m")), None)
        if alt is not None:
            args += ["--alt_pc", hex(alt)]
    if model == "m005":
        child = next((a for s, a in syms.items() if s.endswith("_child")), None)
        if child is not None:
            args += ["--child_pc", hex(child)]
    if count_only:
        args += ["--count_only"]
    if kskip > 0:
        args += ["--events_to_skip", str(kskip)]
    return args

def run(args, outdir):
    os.makedirs(outdir, exist_ok=True)
    with open(os.path.join(outdir, "sim_stdout.log"), "w") as so, \
         open(os.path.join(outdir, "sim_stderr.log"), "w") as se:
        try:
            return subprocess.run(args, stdout=so, stderr=se, cwd=ROOT,
                                  timeout=3600).returncode
        except subprocess.TimeoutExpired:
            return "TIMEOUT"

def parse(outdir):
    result = eligible = injected = exit_code = None
    try:
        with open(os.path.join(outdir, "sim_stdout.log")) as f:
            for line in f:
                m = re.search(r"RESULT=(\d+)", line)
                if m: result = int(m.group(1))
                m = re.search(r"ROB_EXIT_CODE=(\d+)", line)
                if m: exit_code = int(m.group(1))
                m = re.search(r"CHAOS_CLIP_ELIGIBLE_COUNT=(\d+)", line)
                if m: eligible = int(m.group(1))
                m = re.search(r"CHAOS_CLIP_INJECTED=(\d+)", line)
                if m: injected = int(m.group(1))
    except FileNotFoundError:
        pass
    # Oracle: stdout RESULT= where present (M001/M004/M005), else the
    # structured exit-event code (M002 committed-X0 SVC exit).
    oracle = result if result is not None else exit_code
    return oracle, eligible, injected

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--context", default=None)
    ap.add_argument("--phase", default="all",
                    choices=["control", "fault", "all"])
    ap.add_argument("--outroot", default="evidence",
                    help="evidence root dir (round-1 'evidence' / round-2 "
                         "'ROB_FINAL/trace_enhanced/evidence')")
    ap.add_argument("--version", default="trace_enhanced",
                    help="RunVersion tag recorded in results.csv")
    args = ap.parse_args()

    global EV, RESULTS
    EV = os.path.join(ROOT, args.outroot)
    RESULTS = os.path.join(EV, "results.csv")

    syms = load_symbols()
    ctxs = [args.context] if args.context else CONTEXTS
    os.makedirs(EV, exist_ok=True)
    if not os.path.exists(RESULTS):
        with open(RESULTS, "w") as f:
            f.write("model,context,role,result,eligible_n,injected,exit_code,version\n")

    for ctx in ctxs:
        key = (args.model, ctx)
        if key not in syms:
            print(f"[skip] {args.model}_{ctx}: no symbols", file=sys.stderr)
            continue
        s = syms[key]
        base = os.path.join(EV, args.model, ctx)

        # control (count_only = no injection, golden + N)
        if args.phase in ("control", "all"):
            out = os.path.join(base, "control")
            arglist = build_args(args.model, ctx, s, out, count_only=True)
            print(f"[control] {args.model}_{ctx}")
            rc = run(arglist, out)
            res, N, inj = parse(out)
            print(f"  RESULT={res} N={N} injected={inj} rc={rc}")
            with open(RESULTS, "a") as f:
                f.write(f"{args.model},{ctx},control,{res},{N},{inj},{rc},{args.version}\n")

        # fault T01/T02/T03
        if args.phase in ("fault", "all"):
            c_res, N, _ = parse(os.path.join(base, "control"))
            if N is None or N < 3:
                print(f"  [BLOCKED] N={N} < 3")
                continue
            ks = {t: int(math.ceil(p * N))
                  for p, t in ((0.1, "T01"), (0.5, "T02"), (0.9, "T03"))}
            if len(set(ks.values())) < 3:
                print(f"  [BLOCKED] duplicate ordinals {ks}")
                continue
            for t in ("T01", "T02", "T03"):
                k = ks[t]
                out = os.path.join(base, f"fault_{t}")
                arglist = build_args(args.model, ctx, s, out, kskip=k - 1)
                print(f"[fault] {args.model}_{ctx} {t} (K={k}, skip={k-1})")
                rc = run(arglist, out)
                res, elig, inj = parse(out)
                print(f"  RESULT={res} injected={inj} rc={rc}")
                with open(RESULTS, "a") as f:
                    f.write(f"{args.model},{ctx},{t},{res},{N},{inj},{rc},{args.version}\n")

if __name__ == "__main__":
    main()
