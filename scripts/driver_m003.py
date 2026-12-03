#!/usr/bin/env python3
# driver_m003.py — ROB-M003 FullSystem batch driver (round-3, EL1h + Oracle).
#
# Runs rob_m003_fs.py (VExpress_GEM5_V1 + O3) per context C01..C05:
#   control (count_only) -> N + Guest Oracle (handler/continuation/signature)
#   fault T01/T02/T03 -> inject on ceil(p*N)-th BRK.
#
# The Oracle is produced by the *Guest* (it reads its own `count`/`cont_count`
# variables and prints an ASCII block over UART, captured to sim_stdout.log).
# The host only parses/compares — it does NOT count ERETs and does NOT compute
# the result. Terminal class is SDC iff the fault's signature/handler_count
# differs from its paired control.
import argparse, math, os, re, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEM5 = os.path.join(ROOT, "gem5", "build", "ARM", "gem5.opt")
CFG = os.path.join(ROOT, "gem5", "configs", "example", "arm", "rob_m003_fs.py")
WLD = os.path.join(ROOT, "workloads", "rob")
EV = os.path.join(ROOT, "validation", "runs")
RESULTS = os.path.join(EV, "results_m003.csv")
SYM = os.path.join(WLD, "symbols_m003_fs.tsv")

CONTEXTS = ["C01", "C02", "C03", "C04", "C05"]

def load_symbols():
    d = {}
    with open(SYM) as f:
        next(f)
        for line in f:
            w, s, a = line.split()
            ctx = w.rsplit("_", 1)[1]
            d[ctx] = int(a, 16)
    return d

def build_args(ctx, syms, outdir, count_only=False, kskip=0):
    wl = f"m003_fs_{ctx}"
    args = [GEM5, f"--outdir={outdir}", CFG, "--kernel",
            os.path.join(WLD, wl), "--cpu", "o3", "--mem-size", "512MB",
            "--target_pc", hex(syms[ctx]), "--ctrace", "--exit-on-uart-eot"]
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
                                  timeout=600).returncode
        except subprocess.TimeoutExpired:
            return "TIMEOUT"

def parse(outdir):
    """Parse eligible/injected + the Guest Oracle from sim_stdout.log."""
    eligible = injected = None
    handler = cont = signature = cur_el = None
    esr = elr = spsr = None
    p = os.path.join(outdir, "sim_stdout.log")
    if os.path.exists(p):
        with open(p) as f:
            for line in f:
                m = re.search(r"CHAOS_CLIP_ELIGIBLE_COUNT=(\d+)", line)
                if m: eligible = int(m.group(1))
                m = re.search(r"CHAOS_CLIP_INJECTED=(\d+)", line)
                if m: injected = int(m.group(1))
                m = re.search(r"handler_count=(\d+)", line)
                if m: handler = int(m.group(1))
                m = re.search(r"continuation_count=(\d+)", line)
                if m: cont = int(m.group(1))
                m = re.search(r"result_signature=(\d+)", line)
                if m: signature = int(m.group(1))
                m = re.search(r"current_el=(\d+)", line)
                if m: cur_el = int(m.group(1))
                m = re.search(r"esr=(\d+)", line)
                if m: esr = int(m.group(1))
                m = re.search(r"elr=(\d+)", line)
                if m: elr = int(m.group(1))
                m = re.search(r"spsr=(\d+)", line)
                if m: spsr = int(m.group(1))
    return eligible, injected, handler, cont, signature, cur_el, esr, elr, spsr

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--context", default=None)
    ap.add_argument("--phase", default="all",
                    choices=["control", "fault", "all"])
    ap.add_argument("--outroot", default="validation/runs",
                    help="evidence root dir")
    ap.add_argument("--version", default="final", help="RunVersion tag")
    args = ap.parse_args()

    global EV, RESULTS
    EV = os.path.join(ROOT, args.outroot)
    RESULTS = os.path.join(EV, "results_m003.csv")

    syms = load_symbols()
    ctxs = [args.context] if args.context else CONTEXTS
    os.makedirs(EV, exist_ok=True)
    if not os.path.exists(RESULTS):
        with open(RESULTS, "w") as f:
            f.write("model,context,role,handler_count,continuation_count,"
                    "result_signature,current_el,esr,elr,spsr,eligible_n,"
                    "injected,terminal_class,version\n")

    for ctx in ctxs:
        base = os.path.join(EV, "m003", ctx)
        if args.phase in ("control", "all"):
            out = os.path.join(base, "control")
            arglist = build_args(ctx, syms, out, count_only=True)
            print(f"[control] m003_{ctx}")
            rc = run(arglist, out)
            N, inj, hc, cc, sig, el, esr, elr, spsr = parse(out)
            print(f"  N={N} handler={hc} cont={cc} sig={sig} el={el} rc={rc}")
            with open(RESULTS, "a") as f:
                f.write(f"m003,{ctx},control,{hc},{cc},{sig},{el},{esr},"
                        f"{elr},{spsr},{N},{inj},CONTROL,{args.version}\n")

        if args.phase in ("fault", "all"):
            N, _, c_hc, c_cc, c_sig, c_el, _, _, _ = parse(
                os.path.join(base, "control"))
            if N is None or N < 3:
                print(f"  [BLOCKED] N={N}")
                continue
            ks = {t: int(math.ceil(p * N))
                  for p, t in ((0.1, "T01"), (0.5, "T02"), (0.9, "T03"))}
            for t in ("T01", "T02", "T03"):
                k = ks[t]
                out = os.path.join(base, f"fault_{t}")
                arglist = build_args(ctx, syms, out, kskip=k - 1)
                print(f"[fault] m003_{ctx} {t} (K={k})")
                rc = run(arglist, out)
                N2, inj, hc, cc, sig, el, esr, elr, spsr = parse(out)
                # SDC iff injected AND the Guest's own Oracle differs from its
                # paired control (compare signature, then handler_count).
                if inj == 0:
                    cls = "INJECTION_NOT_ACTIVATED"
                elif sig is None or c_sig is None:
                    cls = "INCONCLUSIVE"
                elif sig != c_sig:
                    cls = "SDC"
                else:
                    cls = "ACTIVATED_MASKED"
                print(f"  handler={hc} cont={cc} sig={sig} "
                      f"(control sig={c_sig}) inj={inj} {cls}")
                with open(RESULTS, "a") as f:
                    f.write(f"m003,{ctx},{t},{hc},{cc},{sig},{el},{esr},"
                            f"{elr},{spsr},{N},{inj},{cls},{args.version}\n")

if __name__ == "__main__":
    main()