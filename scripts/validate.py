#!/usr/bin/env python3
# validate.py — ROB result validation & classification.
# Reads driver.py results.csv (SE: m001/m002/m004/m005) and driver_m003.py
# results_m003.csv (FS: m003) from --outroot, then prints per-model/context/
# timing terminal classes and checks the frozen reference statistics
# (75 Fault = 27 SDC + 48 ACTIVATED_MASKED).
import argparse, os, re
from collections import Counter, defaultdict

EXPECTED = {  # model -> (SDC, ACTIVATED_MASKED)
    "m001": (0, 15), "m002": (4, 11), "m003": (15, 0),
    "m004": (4, 11), "m005": (4, 11),
}

def load_se(path):
    """Parse driver.py results.csv -> list of (model, ctx, role, result, N, inj)."""
    rows = []
    if not os.path.exists(path):
        return rows
    seen = set()
    for line in open(path):
        p = line.strip().split(",")
        if len(p) < 7 or p[0] == "model":
            continue
        model, ctx, role = p[0], p[1], p[2]
        result, n, inj = p[3], p[4], p[5]
        key = (model, ctx, role)
        if key in seen:
            continue  # dedup (driver may append across runs)
        seen.add(key)
        rows.append((model, ctx, role, result, n, inj))
    return rows

def load_m003(path):
    """Parse driver_m003.py results_m003.csv -> list."""
    rows = []
    if not os.path.exists(path):
        return rows
    for line in open(path):
        p = line.strip().split(",")
        if len(p) < 12 or p[0] == "model":
            continue
        ctx, role = p[1], p[2]
        sig = p[5]            # result_signature
        inj = p[11]           # injected
        rows.append(("m003", ctx, role, sig, None, inj))
    return rows

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outroot", default="validation/runs",
                    help="driver evidence root")
    ap.add_argument("--expected-check", action="store_true",
                    help="fail (exit 1) if statistics differ from frozen reference")
    args = ap.parse_args()

    rows = load_se(os.path.join(args.outroot, "results.csv"))
    rows += load_m003(os.path.join(args.outroot, "results_m003.csv"))

    controls = [r for r in rows if r[2] == "control"]
    faults = [r for r in rows if r[2].startswith("T")]

    # classify
    by_ctx = {}  # (model, ctx) -> control result
    for r in controls:
        by_ctx[(r[0], r[1])] = r[3]
    stats = Counter()
    model_stats = defaultdict(lambda: Counter())
    for r in faults:
        model, ctx, timing, res = r[0], r[1], r[2], r[3]
        ctrl = by_ctx.get((model, ctx))
        cls = "INJECTION_NOT_ACTIVATED" if int(r[5]) == 0 else (
            "SDC" if (res is not None and ctrl is not None and res != ctrl)
            else "ACTIVATED_MASKED")
        stats[cls] += 1
        model_stats[model][cls] += 1

    print(f"=== ROB validation summary ===")
    print(f"controls : {len(controls)}")
    print(f"faults   : {len(faults)}")
    print(f"classes  : {dict(stats)}")
    print()
    print(f"{'model':6} {'fault':>5} {'SDC':>4} {'MASKED':>6}")
    ok = True
    for m in sorted(model_stats):
        s, mk = model_stats[m].get("SDC", 0), model_stats[m].get("ACTIVATED_MASKED", 0)
        f = model_stats[m].get("SDC", 0) + model_stats[m].get("ACTIVATED_MASKED", 0) + \
            model_stats[m].get("INJECTION_NOT_ACTIVATED", 0)
        exp_s, exp_mk = EXPECTED[m]
        match = (s == exp_s and mk == exp_mk)
        ok &= match
        print(f"{m:6} {f:>5} {s:>4} {mk:>6}  {'OK' if match else f'MISMATCH (expect {exp_s}/{exp_mk})'}")

    if args.expected_check and not ok:
        print("\nVALIDATION FAILED: statistics differ from frozen reference.")
        raise SystemExit(1)
    print("\nVALIDATION PASSED" if ok else "\nVALIDATION MISMATCH (informational)")

if __name__ == "__main__":
    main()