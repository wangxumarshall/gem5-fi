#!/usr/bin/env python3
"""Run IFU 5x3 golden/control/fault campaign and archive raw evidence."""
import csv, hashlib, json, math, os, re, shutil, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEM5 = os.path.join(os.path.dirname(ROOT), "gem5", "build", "ARM", "gem5.opt")
SE = os.path.join(ROOT, "scripts", "ifu_se.py")
MANIFEST = json.load(open(os.path.join(ROOT, "manifest.json")))
RUNS = os.path.join(ROOT, "runs")
CASES = MANIFEST["cases"]
TIMEOUT = 180

# Recorded artifact paths are stored relative to the when_5x3/ root so the
# evidence package is relocatable; never embed the build-server absolute path.
def rel(p):
    try:
        rp = os.path.relpath(p, ROOT)
    except ValueError:
        return p
    return rp if not rp.startswith("..") else p

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest()

def hjson(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()

def parse_pairs(text, cid):
    for line in text.splitlines():
        if line.startswith(cid + ",") or line.startswith("IFU-" + cid + ","):
            vals = [int(x, 16) for x in line.split(",")[1:] if x]
            return [(vals[i], vals[i + 1]) for i in range(0, len(vals) - 1, 2)]
    return []

def parse_jsonl(path):
    ev = []
    if not os.path.exists(path):
        return ev
    for line in open(path, errors="replace"):
        line = line.strip()
        if not line:
            continue
        try:
            ev.append(json.loads(line))
        except Exception:
            pass
    return ev

def run_one(case, role, timing, selector, ordinal, fault, n, pair_id, skip=0, maxc=0):
    rid = "%s-%s-%s" % (case["sample_id"], role, timing)
    out = os.path.join(RUNS, rid, "attempt-0001")
    os.makedirs(out, exist_ok=True)
    m5 = os.path.join(out, "m5out")
    ifu_trace = os.path.join(out, "ifu_trace.jsonl")
    iex_trace = os.path.join(out, "iex_trace.jsonl")
    env = dict(os.environ)
    env.update({
        "IFU_MODEL": case["model"], "IFU_CONTEXT": case["context"],
        "IFU_TIMING_ID": timing, "IFU_RUN_ID": rid,
        "IFU_SAMPLE_ID": case["sample_id"], "IFU_PAIR_ID": pair_id,
        "IFU_WORKLOAD": case["workload_id"],
        "IFU_FAULT_CONFIG": case["model"] + "-" + case["context"],
        "IFU_ORACLE_ID": case["model"] + "-O01",
        "IFU_SELECTOR_MODE": selector, "IFU_SELECT_ORDINAL": str(ordinal),
        "IFU_CALIBRATED_N": str(n), "IFU_SKIP_FIRST": str(skip),
        "IFU_MAX_COUNT": str(maxc),
        "IFU_TARGET_PC": case["target_pc"],
        "IFU_VICTIM_PC": case["victim_pc"], "IFU_DONOR_PC": case["donor_pc"],
        "IFU_TARGET_SEGMENT": case["target_segment"],
        "IFU_ROI_START": case["roi_start"], "IFU_ROI_END": case["roi_end"],
        "IFU_FAULT_ENABLED": "1" if fault else "0",
        "IFU_TRACE_FILE": ifu_trace, "IFU_ELF_SHA256": case["elf_sha256"],
        "IFU_GEM5_COMMIT": "52c29ca7794821e0c1a8e72930e1c39e75e47182+IFU",
        "IFU_BINARY_SHA256": sha256(GEM5),
        "IFU_SEED": "N/A_DETERMINISTIC",
        "IEX_FAULT_ENABLED": "0", "IEX_MODEL": "IFU-OBS",
        "IEX_RUN_ID": rid, "IEX_SAMPLE_ID": case["sample_id"],
        "IEX_PAIR_ID": pair_id, "IEX_CONTEXT": case["context"],
        "IEX_WORKLOAD": case["workload_id"],
        "IEX_TARGET_PC": case["target_pc"], "IEX_ROI_START": case["roi_start"],
        "IEX_ROI_END": case["roi_end"], "IEX_TRACE_FILE": iex_trace,
        "IEX_SEED": "N/A_DETERMINISTIC", "IEX_CORE": "0",
    })
    cmd = [GEM5, "-d", m5, SE, case["elf"]]
    t0 = time.time()
    timed_out = False
    try:
        p = subprocess.run(cmd, env=env, capture_output=True, text=True,
                           timeout=TIMEOUT)
        rc, stdout, stderr = p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired as e:
        timed_out = True
        rc = 124
        stdout = (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
        stderr = (e.stderr or b"").decode() if isinstance(e.stderr, bytes) else (e.stderr or "")
    elapsed = time.time() - t0
    open(os.path.join(out, "stdout.txt"), "w").write(stdout)
    open(os.path.join(out, "stderr.txt"), "w").write(stderr)
    cfg_env = {k: v for k, v in env.items() if k.startswith(("IFU_", "IEX_"))}
    cfg_env.pop("IFU_TRACE_FILE", None); cfg_env.pop("IEX_TRACE_FILE", None)
    cfg_sha = hjson(cfg_env)
    open(os.path.join(out, "config_env.json"), "w").write(
        json.dumps(cfg_env, indent=2, sort_keys=True))
    cfg_ini = os.path.join(m5, "config.ini")
    ifu_ev = parse_jsonl(ifu_trace)
    iex_ev = parse_jsonl(iex_trace)
    end = next((e for e in ifu_ev if e.get("event") == "run_end"), {})
    ieux = next((e for e in iex_ev if e.get("event") == "run_end"), {})
    pairs = parse_pairs(stdout, case["sample_id"])
    guest_exit = "TIMEOUT" if timed_out else (
        "OK" if rc == 0 else "SIMULATOR_ERROR")
    rec = {
        "SampleRunID": rid, "ModelID": case["model"],
        "ContextID": case["context"], "TimingID": timing,
        "Role": role, "FaultEnabled": fault, "Selector": selector,
        "TargetOrdinal": ordinal, "EligibleN_golden": n,
        "EligibleCount_this": end.get("observed_eligible", 0),
        "InjectionApplied": end.get("injection_applied", 0),
        "AppliedEvents": end.get("applied_events", 0),
        "HoldCount": end.get("hold_count", 0),
        "CancelCount": end.get("cancel_count", 0),
        "IEX_Observed": ieux.get("observed_insts", 0),
        "IEX_Committed": ieux.get("committed_observed", 0),
        "IEX_Squashed": ieux.get("squashed_observed", 0),
        "ReturnCode": rc, "TimedOut": timed_out, "GuestExit": guest_exit,
        "ElapsedSeconds": round(elapsed, 3),
        "Pairs": pairs, "PairCount": len(pairs),
        "TracePath": rel(os.path.join(out, "ifu_trace.jsonl")),
        "IEXTracePath": rel(os.path.join(out, "iex_trace.jsonl")),
        "OutputDir": rel(out), "ConfigSHA256": cfg_sha,
        "ELF_SHA256": case["elf_sha256"], "BinarySHA256": sha256(GEM5),
        "ExpectedControlPair": case["expected_control_pair"],
        "ExpectedFaultPair": case["expected_fault_pair"],
        "AttemptTimestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    return rec

def same_pairs(actual, expected):
    exp = [(int(expected[0], 16), int(expected[1], 16))]
    if not actual:
        return False
    return all(p == exp[0] for p in actual)

def any_pair(actual, expected):
    exp = (int(expected[0], 16), int(expected[1], 16))
    return any(p == exp for p in (actual or []))

def classify(rec, case, role):
    if role == "golden":
        return "GOLDEN_OK" if rec["ReturnCode"] == 0 and rec["PairCount"] else "GOLDEN_FAIL"
    if role == "control":
        if rec["ReturnCode"] != 0:
            return "SIMULATOR_ERROR" if not rec["TimedOut"] else "HANG/TIMEOUT"
        if rec["InjectionApplied"] != 0 or rec["AppliedEvents"] != 0:
            return "CONTROL_MUTATION_VIOLATION"
        return ("CONTROL_PASS" if same_pairs(rec["Pairs"], case["expected_control_pair"])
                else "CONTROL_FAIL")
    # fault roles
    if rec["TimedOut"]:
        return "HANG/TIMEOUT"
    if rec["ReturnCode"] != 0:
        return "SIMULATOR_ERROR"
    if not rec["PairCount"]:
        return "TRACE_INCOMPLETE"
    if rec["EligibleCount_this"] == 0:
        return "NO_ELIGIBLE_EVENT"
    if rec["InjectionApplied"] == 0:
        return "INJECTION_NOT_ACTIVATED"
    if case["model"] == "M004":
        if rec["HoldCount"] > 0 and same_pairs(rec["Pairs"], case["expected_control_pair"]):
            return "DELIVERY_DELAY_ONLY"
        if same_pairs(rec["Pairs"], case["expected_control_pair"]):
            return "ACTIVATED_MASKED"
        return "ARCH_STATE_CORRUPTION"
    if any_pair(rec["Pairs"], case["expected_fault_pair"]) and \
       case["expected_fault_pair"] != case["expected_control_pair"]:
        return "SDC"
    if same_pairs(rec["Pairs"], case["expected_control_pair"]):
        return "ACTIVATED_MASKED"
    if any_pair(rec["Pairs"], case["expected_fault_pair"]):
        return "ACTIVATED_MASKED"
    return "ARCH_STATE_CORRUPTION"

def write_eligible(case, ev, path):
    keys = ["event", "event_id", "tick", "seq", "pc", "eligible_ordinal",
            "selected", "anchor_pc", "normal_next", "victim_pc",
            "segment_base", "slot_offset", "old4b", "packet4b",
            "target_offset", "donor_offset", "target_word", "donor_word",
            "queue_depth"]
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        for e in ev:
            if e.get("event", "").endswith("eligible"):
                w.writerow(e)

def committed_range(case, gev, xev):
    order = ["anchor_eligible", "fill_eligible", "word_select_eligible",
             "queue_head_eligible"]
    evs = [e for e in gev if e.get("event") in order]
    if not evs:
        return 0, 0
    commits = {e.get("seq") for e in xev if e.get("event") == "commit"}
    tpc = int(case["target_pc"], 16)
    decs = [e for e in gev if e.get("event") == "decoder_word"]
    flags = []
    for e in evs:
        ok = False
        if case["model"] in ("M001", "M004"):
            ok = e.get("seq") in commits
        else:
            cand = [d for d in decs if int(d.get("pc", "0x0"), 16) == tpc and
                    d.get("tick", 0) >= e.get("tick", 0)]
            ok = bool(cand) and cand[0].get("seq") in commits
        flags.append(ok)
    if not any(flags):
        return len(evs), 0
    first = flags.index(True)
    last = len(flags) - 1 - flags[::-1].index(True)
    return first, last - first + 1


def main():
    if not os.path.exists(GEM5):
        raise SystemExit("missing gem5 binary: " + GEM5)
    os.makedirs(RUNS, exist_ok=True)
    golden_dir = os.path.join(ROOT, "golden")
    os.makedirs(golden_dir, exist_ok=True)
    status = []
    timing = []
    controls = []
    for case in CASES:
        sid = case["sample_id"]
        cid = "CTRL-" + sid
        g0 = run_one(case, "golden0", "NONE", "CENSUS", 0, False, 0, cid)
        gev0 = parse_jsonl(g0["TracePath"])
        xev0 = parse_jsonl(g0["IEXTracePath"])
        skip, maxc = committed_range(case, gev0, xev0)
        g = g0 if (skip == 0 and maxc == 0) else run_one(
            case, "golden", "NONE", "CENSUS", 0, False, 0, cid, skip, maxc)
        gev = parse_jsonl(g["TracePath"])
        write_eligible(case, gev, os.path.join(golden_dir, sid + "_eligible.csv"))
        N = int(g["EligibleCount_this"])
        ords = [math.ceil(0.1 * N), math.ceil(0.5 * N), math.ceil(0.9 * N)] if N else [0, 0, 0]
        distinct = len(set(ords)) == 3 if N >= 3 else False
        plan = {"SampleID": sid, "ModelID": case["model"],
                "ContextID": case["context"], "N": N,
                "Ordinals": ords, "Distinct": distinct,
                "Blocked": (N < 3 or not distinct), "SkipFirst": skip,
                "MaxCount": maxc,
                "Golden0Run": g0["SampleRunID"],
                "GoldenRun": g["SampleRunID"]}
        timing.append(plan)
        g["Terminal"] = classify(g, case, "golden")
        g["GoldenN"] = N
        status.append(g)
        c = run_one(case, "control", "TCTRL", "CENSUS", 0, False, N, cid, skip, maxc)
        c["Terminal"] = classify(c, case, "control")
        c["GoldenN"] = N
        status.append(c)
        controls.append(c)
        if plan["Blocked"]:
            for tid in ("T01", "T02", "T03"):
                status.append({"SampleRunID": sid + "-FAULT-" + tid,
                               "ModelID": case["model"],
                               "ContextID": case["context"], "TimingID": tid,
                               "Role": "fault", "Terminal": "NO_ELIGIBLE_EVENT"
                               if N == 0 else "INJECTION_NOT_ACTIVATED",
                               "BlockedReason": "N<3 or ordinals not distinct",
                               "GoldenN": N, "TargetOrdinal": 0})
            continue
        if case["model"] not in getattr(main, "piloted", set()):
            main.piloted = getattr(main, "piloted", set())
            main.piloted.add(case["model"])
            p = run_one(case, "pilot", "T02", "ORDINAL", ords[1], True, N, sid, skip, maxc)
            p["Terminal"] = classify(p, case, "pilot")
            p["GoldenN"] = N
            status.append(p)
        for tid, K in zip(("T01", "T02", "T03"), ords):
            f = run_one(case, "fault", tid, "ORDINAL", K, True, N, sid, skip, maxc)
            f["Terminal"] = classify(f, case, "fault")
            f["GoldenN"] = N
            f["TargetOrdinal"] = K
            status.append(f)
        print("%s N=%d ords=%s" % (sid, N, ords), flush=True)
    keys = ["SampleRunID", "ModelID", "ContextID", "TimingID", "Role",
            "FaultEnabled", "Selector", "TargetOrdinal", "GoldenN",
            "EligibleCount_this", "InjectionApplied", "AppliedEvents",
            "HoldCount", "CancelCount", "IEX_Observed", "IEX_Committed",
            "IEX_Squashed", "ReturnCode", "TimedOut", "GuestExit",
            "PairCount", "ElapsedSeconds", "Terminal", "BlockedReason",
            "TracePath", "IEXTracePath", "OutputDir", "ConfigSHA256",
            "ELF_SHA256", "BinarySHA256", "AttemptTimestamp"]
    with open(os.path.join(ROOT, "campaign_status.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        for r in status:
            w.writerow(r)
    json.dump(status, open(os.path.join(ROOT, "campaign_status.json"), "w"),
              indent=2)
    json.dump(timing, open(os.path.join(ROOT, "timing_plan.json"), "w"), indent=2)
    print("done:", len(status), "runs")

if __name__ == "__main__":
    main()
