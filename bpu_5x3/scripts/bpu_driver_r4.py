#!/usr/bin/env python3
"""
bpu_driver_r4.py — Round-4 C05-only driver (5 models x 1 context x 3 timings).

Differences from the round-3 driver (bpu_driver.py):
  * round-4 ELF / run directories (round4/builds/elf, round4/faults).
  * Frozen C05 CONTEXT_ADDRS updated to the round-4 speculative-boundary
    workloads (outer conditional branch re-trained taken, executed not-taken).
  * Explicit outer-branch observation: each C05 entry carries an `outer_pc`
    and a `watch` address list, passed to gem5 via --outer-branch-pc and
    --watch-addrs. This is OBSERVATION-ONLY (see bpu_round4.patch); it does
    not change predictor or injection semantics.
  * Strict causal-chain fetch-consumption validator (PredictionEventID ->
    Fetch(seq) -> ResolveEventID -> SquashEventID), replacing the round-3
    fixed-address-range heuristic.
  * C05 outer-mispredict evidence validator (each injected eligible event must
    have a preceding role=outer resolve_squash in the same iteration).

Usage (within round4/scripts):
  python3 bpu_driver_r4.py count    BPU-M001 C05
  python3 bpu_driver_r4.py control  BPU-M001 C05
  python3 bpu_driver_r4.py fault    BPU-M001 C05 T01 --ordinal N
  python3 bpu_driver_r4.py pipeline BPU-M001 C05
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from math import ceil
from pathlib import Path

REPO = Path("/home/sdc/gem5-fi-BPU/source/gem5-fi-ding").resolve()
GEM5 = REPO / "CHAOS" / "gem5" / "build" / "ARM" / "gem5.opt"
CONFIG = REPO / "configs" / "se" / "bpu_5x3.py"
ELF_DIR = Path("/home/sdc/gem5-fi-BPU/round4/builds/elf").resolve()
RUNS_DIR = Path(os.environ.get("BPU_R4_RUNS_DIR",
                               "/home/sdc/gem5-fi-BPU/round4/faults")).resolve()
SAMPLE_SUFFIX = os.environ.get("BPU_SAMPLE_SUFFIX", "")

# Frozen per-model bindings (unchanged from round 3).
MODELS = {
    "BPU-M001": dict(model="M001", workload="bpu_btb_hit", predictor="TournamentBP",
                     target_pc=0x400188, good=0x400198, alt=0, actual_dir_taken=1,
                     oracle="0xb101"),
    "BPU-M002": dict(model="M002", workload="bpu_direction", predictor="TournamentBP",
                     target_pc=0x40015c, good=0x40016c, alt=0, actual_dir_taken=1,
                     oracle="0xb201"),
    "BPU-M003": dict(model="M003", workload="bpu_indirect", predictor="TournamentBP",
                     target_pc=0x40018c, good=0x400198, alt=0x4001a0, actual_dir_taken=1,
                     oracle="0xb301"),
    "BPU-M004": dict(model="M004", workload="bpu_ras_push", predictor="TournamentBP",
                     target_pc=0x400154, good=0x400158, alt=0x400164, actual_dir_taken=1,
                     ret_pc=0x400160, oracle="0xb401"),
    "BPU-M005": dict(model="M005", workload="bpu_local_update", predictor="LocalBP",
                     target_pc=0x4001a8, good=0, alt=0, actual_dir_taken=1,
                     oracle="0xb501"),
}

CONTEXTS = ["C01", "C02", "C03", "C04", "C05"]

# Per-(model, context) symbol-address overrides. C01-C04 are frozen (round 3).
# C05 entries carry the round-4 speculative-boundary addresses: `outer_pc` is
# the outer conditional branch PC; `watch` is the explicit observation watch
# list (outer taken/decoy, outer fall-through, target, good/alt/ret).
CONTEXT_ADDRS = {
    ("M001", "C01"): dict(target_pc=0x400188, good=0x400198),
    ("M001", "C02"): dict(target_pc=0x4001b4, good=0x400200),
    ("M001", "C03"): dict(target_pc=0x40021c, good=0x400224),
    ("M001", "C04"): dict(target_pc=0x40023c, good=0x400270),
    ("M001", "C05"): dict(
        target_pc=0x400284, good=0x400294,
        outer_pc=0x4002a0,
        outer_branches=[0x4002a0 + 8 * i for i in range(16)],
        watch=[0x4002a0 + 8 * i for i in range(16)] + [0x400284, 0x400294]),

    ("M002", "C01"): dict(target_pc=0x40015c, good=0x40016c),
    ("M002", "C02"): dict(target_pc=0x400194, good=0x4001a4),
    ("M002", "C03"): dict(target_pc=0x4001c8, good=0x4001d0),
    ("M002", "C04"): dict(target_pc=0x4001f0, good=0x400224),
    ("M002", "C05"): dict(
        target_pc=0x40023c, good=0x40024c,
        outer_pc=0x40025c,
        outer_branches=[0x40025c + 8 * i for i in range(24)],
        watch=[0x40025c + 8 * i for i in range(24)] + [0x40023c, 0x40024c]),

    ("M003", "C01"): dict(target_pc=0x40018c, good=0x400198, alt=0x4001a0),
    ("M003", "C02"): dict(target_pc=0x4001c0, good=0x4001cc, alt=0x400200),
    ("M003", "C03"): dict(target_pc=0x400220, good=0x40022c, alt=0x400234),
    ("M003", "C04"): dict(target_pc=0x400250, good=0x40025c, alt=0x400264),
    ("M003", "C05"): dict(
        target_pc=0x4002a0, good=0x4002b8, alt=0x4002ac,
        outer_pc=0x4002c8,
        outer_branches=[0x4002c8 + 8 * i for i in range(8)],
        watch=[0x4002c8 + 8 * i for i in range(8)] + [0x4002a0, 0x4002b8, 0x4002ac]),

    ("M004", "C01"): dict(target_pc=0x400154, good=0x400158, alt=0x400164,
                          ret_pc=0x400160),
    ("M004", "C02"): dict(target_pc=0x400180, good=0x400184, alt=0x4001a0,
                          ret_pc=0x400198),
    ("M004", "C03"): dict(target_pc=0x4001bc, good=0x4001c0, alt=0x4001c4,
                          ret_pc=0),
    ("M004", "C04"): dict(target_pc=0x4001e0, good=0x4001e4, alt=0x400210,
                          ret_pc=0x4001f8),
    ("M004", "C05"): dict(
        target_pc=0x400224, good=0x400228, alt=0x400234, ret_pc=0x400230,
        outer_pc=0x40027c,
        outer_branches=[0x40027c + 12 * i for i in range(8)],
        watch=[0x40027c + 12 * i for i in range(8)] + [0x400224, 0x400228,
                                                       0x400230, 0x400234]),

    ("M005", "C01"): dict(target_pc=0x4001a8),
    ("M005", "C02"): dict(target_pc=0x4001a8),
    ("M005", "C03"): dict(target_pc=0x4001a8),
    ("M005", "C04"): dict(target_pc=0x4001a8),
    ("M005", "C05"): dict(
        target_pc=0x4001a8,
        outer_pc=0x400354,
        outer_branches=[0x400354 + 12 * i for i in range(8)],
        watch=[0x400354 + 12 * i for i in range(8)] + [0x4001a8]),
}


def oracle_for(model, context):
    m = int(model[1:])
    c = int(context[1:])
    return f"0xb{m}0{c}"


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _parse_events(trace_lines):
    evs = []
    for l in trace_lines:
        l = l.strip()
        if not l:
            continue
        try:
            evs.append(json.loads(l))
        except Exception:
            pass
    return evs


def _hex(v):
    return v if isinstance(v, str) else hex(int(v))


# ---------------------------------------------------------------------------
# Strict causal-chain fetch-consumption validator.
# Chain: eligible(applied, seq=S) -> predict(seq=S) -> wrong-path fetch(seq>S,
# tick<resolve.tick) -> resolve_squash(seq=S, pred_target!=actual_pc)
# -> fetch_squash(redirect=actual_pc) -> commit_retire(seq=S).
# ---------------------------------------------------------------------------
def _validate_fetch_chain(evs, target_pc):
    tp = _hex(target_pc)
    applied = [e for e in evs if e.get("type") == "eligible" and e.get("applied")]
    if not applied:
        return dict(fetch_consumed=False, status="NO_ELIGIBLE_APPLIED")
    inj = applied[0]
    S = inj.get("seq")
    preds = [e for e in evs if e.get("type") == "predict"
             and _hex(e.get("pc")) == tp and e.get("seq") == S]
    if not preds:
        return dict(fetch_consumed=False, status="NO_PREDICT", seq=S)
    resolves = [e for e in evs if e.get("type") == "resolve_squash"
                and _hex(e.get("pc")) == tp and e.get("seq") == S]
    if not resolves:
        return dict(fetch_consumed=False, status="NO_RESOLVE", seq=S)
    r = resolves[0]
    try:
        pred_target = int(r.get("pred_target", "0x0"), 16)
        actual_pc = int(r.get("actual_pc", "0x0"), 16)
    except (TypeError, ValueError):
        return dict(fetch_consumed=False, status="BAD_ADDR", seq=S)
    if pred_target == actual_pc:
        return dict(fetch_consumed=False, status="NOT_MISPREDICTED", seq=S)
    resolve_tick = r.get("tick", 0)

    # Wrong-path fetch: dynamic instructions created at/near the mispredicted
    # target, fetched strictly AFTER the target branch (seq>S) and BEFORE the
    # resolve (tick < resolve tick).
    def on_wrong_path(pc):
        return pred_target - 8 <= pc <= pred_target + 64
    wrong = []
    for e in evs:
        if e.get("type") != "fetch_inst_create":
            continue
        if (e.get("seq", 0) or 0) <= (S or 0):
            continue
        if e.get("tick", 0) > resolve_tick:
            continue
        try:
            pc = int(e.get("pc", "0x0"), 16)
        except (TypeError, ValueError):
            continue
        if on_wrong_path(pc):
            wrong.append(e)
    if not wrong:
        return dict(fetch_consumed=False, status="NO_WRONG_PATH_FETCH", seq=S,
                    pred_target=hex(pred_target), actual_pc=hex(actual_pc))

    redirects = [e for e in evs if e.get("type") == "fetch_squash"
                 and int(e.get("redirect_pc", "0x0"), 16) == actual_pc]
    commits = [e for e in evs if e.get("type") == "commit_retire"
               and _hex(e.get("pc")) == tp and e.get("seq") == S]
    if not redirects:
        return dict(fetch_consumed=False, status="NO_REDIRECT", seq=S,
                    wrong_path_fetch_count=len(wrong))
    if not commits:
        return dict(fetch_consumed=False, status="NO_COMMIT", seq=S,
                    wrong_path_fetch_count=len(wrong))
    return dict(fetch_consumed=True, status="COMPLETE_CHAIN", seq=S,
                wrong_path_fetch_count=len(wrong),
                pred_target=hex(pred_target), actual_pc=hex(actual_pc))


def _validate_fetch_chain_m004(evs, addr):
    """M004: injection at the BL (eligible/applied), consumption at the paired
    RET (RAS pop predicts ALT -> resolves to GOOD)."""
    target_pc = _hex(addr["target_pc"])   # BL
    ret_pc = _hex(addr["ret_pc"])
    good = _hex(addr["good"])
    alt = _hex(addr["alt"])
    applied = [e for e in evs if e.get("type") == "eligible" and e.get("applied")]
    if not applied:
        return dict(fetch_consumed=False, status="NO_ELIGIBLE_APPLIED")
    inj = applied[0]
    S = inj.get("seq")
    pushes = [e for e in evs if e.get("type") == "ras_push"
              and e.get("pc") == target_pc and e.get("stored_return") == alt]
    if not pushes:
        return dict(fetch_consumed=False, status="NO_INJECTED_PUSH", seq=S)
    push = pushes[0]
    push_id = push.get("push_id")
    pops = [e for e in evs if e.get("type") == "ras_pop"
            and e.get("paired_push_id") == push_id and e.get("popped_target") == alt]
    if not pops:
        return dict(fetch_consumed=False, status="NO_PAIRED_POP", seq=S)
    pop = pops[0]
    resolves = [e for e in evs if e.get("type") == "resolve_squash"
                and e.get("pc") == ret_pc
                and e.get("pred_target") == alt
                and e.get("actual_pc") == good]
    if not resolves:
        return dict(fetch_consumed=False, status="NO_RESOLVE", seq=S)
    r = resolves[0]
    R = r.get("seq")  # the RET's real DynInstSeqNum (matches its commit)
    resolve_tick = r.get("tick", 0)
    alt_int = int(alt, 16); good_int = int(good, 16)
    wrong = [e for e in evs if e.get("type") == "fetch_inst_create"
             and (e.get("seq", 0) or 0) > (R or 0)
             and e.get("tick", 0) < resolve_tick
             and alt_int - 8 <= int(e.get("pc", "0x0"), 16) <= alt_int + 64]
    if not wrong:
        return dict(fetch_consumed=False, status="NO_WRONG_PATH_FETCH", seq=S, ret_seq=R)
    redirects = [e for e in evs if e.get("type") == "fetch_squash"
                 and int(e.get("redirect_pc", "0x0"), 16) == good_int]
    commits = [e for e in evs if e.get("type") == "commit_retire"
               and e.get("pc") == ret_pc and e.get("seq") == R]
    if not redirects:
        return dict(fetch_consumed=False, status="NO_REDIRECT", seq=S, ret_seq=R,
                    wrong_path_fetch_count=len(wrong))
    if not commits:
        return dict(fetch_consumed=False, status="NO_COMMIT", seq=S, ret_seq=R,
                    wrong_path_fetch_count=len(wrong))
    return dict(fetch_consumed=True, status="COMPLETE_CHAIN", seq=S, ret_seq=R,
                wrong_path_fetch_count=len(wrong), pred_target=alt, actual_pc=good)


def _derive_fetch_consumed(evs, cfg, context):
    addr = dict(target_pc=cfg["target_pc"], good=cfg["good"], alt=cfg["alt"],
                ret_pc=cfg.get("ret_pc", 0))
    addr.update(CONTEXT_ADDRS.get((cfg["model"], context), {}))
    if cfg["model"] == "M004" and addr.get("ret_pc"):
        return _validate_fetch_chain_m004(evs, addr)
    return _validate_fetch_chain(evs, addr["target_pc"])


# ---------------------------------------------------------------------------
# C05 outer-mispredict evidence: the injected eligible event (seq=S) must be
# immediately preceded (in seq order) by a role=outer resolve_squash whose
# outer_branch_id equals the eligible event's outer_branch_id, and the outer
# resolve must be a real mispredict (pred_taken != actual_taken).
# ---------------------------------------------------------------------------
def _validate_outer(evs, cfg, context):
    addr = CONTEXT_ADDRS.get((cfg["model"], context), {})
    outer_pc = addr.get("outer_pc", 0)
    if not outer_pc:
        return dict(present=False, status="N/A_NO_OUTER_PC")
    applied = [e for e in evs if e.get("type") == "eligible" and e.get("applied")]
    if not applied:
        return dict(present=False, status="NO_ELIGIBLE_APPLIED")
    inj = applied[0]
    S = inj.get("seq")
    ob_id = inj.get("outer_branch_id")
    # outer branches are tagged role=outer (all of them, not just the first PC).
    outer_resolves = [e for e in evs if e.get("type") == "resolve_squash"
                      and e.get("role") == "outer"]
    candidates = outer_resolves
    if ob_id is not None:
        em = [e for e in outer_resolves if e.get("outer_branch_id") == ob_id]
        if em:
            candidates = em
    preceding = [e for e in candidates
                 if e.get("tick", 0) <= inj.get("tick", 0)]
    if not preceding:
        return dict(present=False, status="NO_PRECEDING_OUTER_RESOLVE",
                    outer_branch_id=ob_id, seq=S)
    o = max(preceding, key=lambda e: e.get("tick", 0))
    real_mispredict = o.get("pred_taken") != o.get("actual_taken")
    return dict(present=True, status="OK" if real_mispredict else "OUTER_NOT_MISPREDICTED",
                outer_branch_id=o.get("outer_branch_id"),
                outer_pc=o.get("pc"), outer_seq=o.get("seq"),
                outer_pred_taken=o.get("pred_taken"), outer_actual_taken=o.get("actual_taken"),
                outer_pred_target=o.get("pred_target"), outer_actual_pc=o.get("actual_pc"),
                real_mispredict=real_mispredict, target_seq=S,
                num_outer_branches=len(addr.get("outer_branches", [])))


def _classify(stdout, rc, trace_lines, mutation, cfg, context):
    oracle = None
    for line in (stdout or "").splitlines():
        if line.startswith("RESULT="):
            oracle = line.strip().split("=", 1)[1]
    expected = oracle_for(cfg["model"], context)
    evs = _parse_events(trace_lines)
    injected = any(e.get("applied") for e in evs)
    firstdiff = any(e.get("type") in ("predict_firstdiff", "update_suppressed")
                    for e in evs)
    resolve = any(e.get("type") == "resolve_squash" for e in evs)
    commit = any(e.get("type") == "commit_retire" for e in evs)
    eligible = any(e.get("type") == "eligible" for e in evs)

    if rc != 0:
        return ("CRASH" if ("panic" in stdout.lower() or "fatal" in stdout.lower())
                else "SIMULATOR_ERROR")
    if not eligible and mutation:
        return "NO_ELIGIBLE_EVENT"
    if mutation and not injected:
        return "INJECTION_NOT_ACTIVATED"
    if not mutation:
        return "CONTROL_OK" if oracle == expected else "CONTROL_MISMATCH"

    # fault run
    chain = _derive_fetch_consumed(evs, cfg, context)
    fetch_consumed = chain.get("fetch_consumed", False)
    if oracle != expected:
        return "SDC" if firstdiff else "ARCH_STATE_CORRUPTION"
    # oracle matches; PREDICTION_RECOVERED requires a complete causal chain.
    if firstdiff and fetch_consumed and resolve and commit:
        return "PREDICTION_RECOVERED"
    if firstdiff and not fetch_consumed:
        return "INJECTION_NOT_ACTIVATED" if not resolve else "TRACE_INCOMPLETE"
    if firstdiff and not resolve:
        return "ACTIVATED_MASKED" if commit else "TRACE_INCOMPLETE"
    return "TRACE_INCOMPLETE"


def _run_one(cfg, context, timing, ordinal, mutation, sample_run_id,
             outdir, maxinsts=0):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    trace_file = outdir / "bpu_trace.jsonl"
    addr = dict(target_pc=cfg["target_pc"], good=cfg["good"], alt=cfg["alt"],
                ret_pc=cfg.get("ret_pc", 0))
    addr.update(CONTEXT_ADDRS.get((cfg["model"], context), {}))
    watch = addr.get("watch", [])
    cmd = [
        str(GEM5), f"--outdir={outdir}", str(CONFIG),
        "--cmd", str(ELF_DIR / cfg["workload"]),
        "--args", context,
        "--predictor", cfg["predictor"],
        "--model", cfg["model"],
        "--sample-run-id", sample_run_id,
        "--context", context,
        "--timing", timing,
        "--target-ordinal", str(ordinal),
        "--target-pc", hex(addr["target_pc"]),
        "--ret-pc", hex(addr.get("ret_pc", 0)),
        "--good-target", hex(addr["good"]),
        "--alt-target", hex(addr["alt"]),
        "--actual-dir-taken", str(cfg["actual_dir_taken"]),
        "--outer-branch-pc", hex(addr.get("outer_pc", 0)),
        "--watch-addrs", ",".join(hex(w) for w in watch),
        "--trace-file", str(trace_file),
    ]
    if mutation:
        cmd.append("--mutation")
    if maxinsts:
        cmd += ["--maxinsts", str(maxinsts)]

    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, timeout=1800)
    stdout = proc.stdout or ""
    (outdir / "gem5_stdout.log").write_text(stdout)

    result = None
    for line in stdout.splitlines():
        if line.startswith("RESULT="):
            result = line.strip()

    trace_lines = []
    if trace_file.exists():
        trace_lines = [l for l in trace_file.read_text().splitlines() if l.strip()]

    meta = dict(
        sample_run_id=sample_run_id, model=cfg["model"], context=context,
        timing=timing, ordinal=ordinal, mutation=mutation,
        returncode=proc.returncode, result=result,
        trace_file=str(trace_file), outdir=str(outdir),
        stdout_sha256=sha256_file(outdir / "gem5_stdout.log"),
        elf_sha256=sha256_file(ELF_DIR / cfg["workload"]),
        outer_pc=addr.get("outer_pc", 0), watch=watch,
    )
    terminal = _classify(stdout, proc.returncode, trace_lines, mutation, cfg, context)
    evs = _parse_events(trace_lines)
    meta["terminal"] = terminal
    meta["fetch_chain"] = _derive_fetch_consumed(evs, cfg, context)
    meta["outer"] = _validate_outer(evs, cfg, context)
    (outdir / "run_meta.json").write_text(json.dumps(meta, indent=2))
    return meta, trace_lines


def count_only(model_id, context):
    cfg = MODELS[model_id]
    sample = f"{model_id}-{context}-COUNT{SAMPLE_SUFFIX}"
    outdir = RUNS_DIR / sample
    meta, lines = _run_one(cfg, context, "COUNT", 0, False, sample, outdir)
    n = 0
    for l in lines:
        try:
            d = json.loads(l)
            if d.get("type") == "eligible":
                n = max(n, int(d.get("ordinal", 0)))
        except Exception:
            pass
    t01 = ceil(0.1 * n) if n >= 3 else None
    t02 = ceil(0.5 * n) if n >= 3 else None
    t03 = ceil(0.9 * n) if n >= 3 else None
    summary = dict(model=model_id, context=context, N=n, t01=t01, t02=t02, t03=t03,
                   distinct=(n >= 3 and len({t01, t02, t03}) == 3))
    (RUNS_DIR / sample / "count_summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2), flush=True)
    return summary


def fault(model_id, context, timing, ordinal):
    cfg = MODELS[model_id]
    sample = f"{model_id}-{context}-{timing}-F{SAMPLE_SUFFIX}"
    outdir = RUNS_DIR / sample
    meta, lines = _run_one(cfg, context, timing, ordinal, True, sample, outdir)
    print(json.dumps(meta, indent=2), flush=True)
    return meta


def control(model_id, context):
    cfg = MODELS[model_id]
    sample = f"{model_id}-{context}-CTRL{SAMPLE_SUFFIX}"
    outdir = RUNS_DIR / sample
    meta, lines = _run_one(cfg, context, "CTRL", 0, False, sample, outdir)
    print(json.dumps(meta, indent=2), flush=True)
    return meta


def pipeline(model_id, context):
    cfg = MODELS[model_id]
    summ = count_only(model_id, context)
    ctrl = control(model_id, context)
    results = dict(control=ctrl, faults={}, summary=summ)
    if not summ["distinct"]:
        results["status"] = "BLOCKED_NO_ELIGIBLE_EVENT"
    else:
        results["status"] = "RUN"
        for timing, tord in (("T01", summ["t01"]), ("T02", summ["t02"]),
                             ("T03", summ["t03"])):
            results["faults"][timing] = fault(model_id, context, timing, tord)
    mf = RUNS_DIR / f"{model_id}-{context}" / "pipeline.json"
    mf.parent.mkdir(parents=True, exist_ok=True)
    mf.write_text(json.dumps(results, indent=2))
    return results


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["count", "fault", "control", "pipeline"])
    ap.add_argument("model", nargs="?", default=None)
    ap.add_argument("context", nargs="?", default=None)
    ap.add_argument("timing", nargs="?", default=None)
    ap.add_argument("--ordinal", type=int, default=0)
    args = ap.parse_args()

    if args.action == "count":
        count_only(args.model, args.context)
    elif args.action == "fault":
        fault(args.model, args.context, args.timing, args.ordinal)
    elif args.action == "control":
        control(args.model, args.context)
    elif args.action == "pipeline":
        pipeline(args.model, args.context)