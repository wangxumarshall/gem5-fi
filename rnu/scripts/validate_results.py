#!/usr/bin/env python3
"""Validate a reproduced RNU campaign against the frozen Clean Start oracle."""
import csv, os, re, sys, glob, collections

RNU = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNS = os.environ.get("RUNS", os.path.join(RNU, "runs"))
ORA = os.path.join(RNU, "oracles", "clean_start_analysis.tsv")
errors = []
report = []

def rows(path):
    return list(csv.DictReader(open(path), delimiter="\t"))

def csv_ok(path):
    rr = list(csv.reader(open(path)))
    n = len(rr[0])
    return (all(len(x) == n for x in rr) and
            len({int(x[0]) for x in rr[1:]}) == len(rr) - 1 and
            all(int(x[1]) < int(x[0]) for x in rr[1:]))

# 1. Trace invariants for all delivered trace families in runs/traces.
traces = sorted(set(glob.glob(os.path.join(RUNS, "traces", "*.csv"))))
bad = [t for t in traces if not csv_ok(t)]
report.append(["trace_csv_files", len(traces), "bad", len(bad)])
if bad:
    errors.append("CSV/EventID invariant failures: %d" % len(bad))

# 2. Campaign counts.
faults = rows(os.path.join(RUNS, "analysis.tsv"))
if len(faults) != 60:
    errors.append("fault rows %d != 60" % len(faults))
if any(r["applied"] != "True" for r in faults):
    errors.append("some fault not applied")
ctl = [d for d in glob.glob(os.path.join(RUNS, "samples", "CTRL-*"))]
if len(ctl) != 20:
    errors.append("control dirs %d != 20" % len(ctl))
report.append(["fault_runs", len(faults), "controls", len(ctl)])

# 3. Oracle semantic comparison.
oracle = {r["sample"]: r for r in rows(ORA)}
fields = ["model", "context", "timing", "ordinal", "applied", "fault_seq",
          "fault_phys", "fault_value", "output", "control_output", "terminal"]
diffs = []
for r in faults:
    o = oracle.get(r["sample"])
    if not o:
        diffs.append((r["sample"], "missing_oracle", "", ""))
        continue
    for f in fields:
        if r.get(f, "") != o.get(f, ""):
            diffs.append((r["sample"], f, o.get(f, ""), r.get(f, "")))
report.append(["oracle_field_diffs", len(diffs)])
for d in diffs[:50]:
    report.append(["DIFF"] + list(d))
if diffs:
    errors.append("semantic oracle differences: %d" % len(diffs))

# 4. Timing plan equality.
plan_now = { (r["model"], r["context"]): r for r in rows(os.path.join(RUNS, "prescan", "timing_plan.tsv")) }
plan_ora = { (r["model"], r["context"]): r for r in rows(os.path.join(RNU, "oracles", "timing_plan.tsv")) }
plan_diff = []
for k, o in plan_ora.items():
    n = plan_now.get(k)
    if not n or any(n[x] != o[x] for x in ("N", "T01", "T02", "T03", "status")):
        plan_diff.append(k)
report.append(["timing_plan_diffs", len(plan_diff)])
if plan_diff:
    errors.append("timing plan differences: %s" % plan_diff)

# 5. M003 mechanics.
m3 = 0
for r in faults:
    if r["model"] != "M003":
        continue
    tr = list(csv.DictReader(open(os.path.join(RUNS, "traces", r["sample"] + ".csv"))))
    df = [e for e in tr if e["EventType"] == "M003_INJECT_DEFER"]
    ad = [e for e in tr if e["EventType"] == "M003_ADDREG"]
    if len(df) == 1 and len(ad) == 1 and int(ad[0]["Tick"]) - int(df[0]["Tick"]) == 3080:
        m3 += 1
report.append(["m003_defer_addreg_3080", m3])
if m3 != 15:
    errors.append("M003 mechanics ok only %d/15" % m3)

# 6. M004 ready/consumer.
m4 = 0
for r in faults:
    if r["model"] != "M004":
        continue
    tr = list(csv.DictReader(open(os.path.join(RUNS, "traces", r["sample"] + ".csv"))))
    sup = [e for e in tr if e["EventType"] == "M004_INJECT_SUPPRESS"]
    he = [e for e in tr if e["EventType"] == "M004_HISTORY_ENTRY" and sup and e["Seq"] == sup[0]["Seq"]]
    if sup and he and "ready=1" in he[0]["Note"]:
        m4 += 1
report.append(["m004_ready_suppress", m4])
if m4 != 15:
    errors.append("M004 ready/suppress ok only %d/15" % m4)

out = os.path.join(RNU, "validation", "reproduction_validation.tsv")
with open(out, "w") as f:
    w = csv.writer(f, delimiter="\t")
    w.writerow(["check", "value1", "value2", "value3"])
    for r in report:
        w.writerow(r)
print("wrote", out)
for r in report:
    print("\t".join(map(str, r)))
if errors:
    print("VALIDATION FAILED")
    for e in errors:
        print(" -", e)
    sys.exit(1)
print("VALIDATION PASSED")
