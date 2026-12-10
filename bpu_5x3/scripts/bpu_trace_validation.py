#!/usr/bin/env python3
"""
bpu_trace_validation.py — pure, self-contained BPU trace validation logic.

No filesystem access outside what the caller provides; no round3/round4 absolute
paths; no gem5 execution. Only frozen symbol addresses + strict causal-chain
validators (used by validate_fetch_consumption.py and rebuild_m004_ras_audit.py).
"""
import json
import subprocess
from pathlib import Path

# Frozen per-model bindings (target/good/alt/ret) and per-(model,context) overrides.
MODELS = {
    "M001": dict(target_pc=0x400188, good=0x400198, alt=0, ret_pc=0),
    "M002": dict(target_pc=0x40015c, good=0x40016c, alt=0, ret_pc=0),
    "M003": dict(target_pc=0x40018c, good=0x400198, alt=0x4001a0, ret_pc=0),
    "M004": dict(target_pc=0x400154, good=0x400158, alt=0x400164, ret_pc=0x400160),
    "M005": dict(target_pc=0x4001a8, good=0, alt=0, ret_pc=0),
}
CONTEXT_ADDRS = {
    ("M001", "C01"): dict(target_pc=0x400188, good=0x400198),
    ("M001", "C02"): dict(target_pc=0x4001b4, good=0x400200),
    ("M001", "C03"): dict(target_pc=0x40021c, good=0x400224),
    ("M001", "C04"): dict(target_pc=0x40023c, good=0x400270),
    ("M001", "C05"): dict(target_pc=0x400284, good=0x400294),
    ("M002", "C01"): dict(target_pc=0x40015c, good=0x40016c),
    ("M002", "C02"): dict(target_pc=0x400194, good=0x4001a4),
    ("M002", "C03"): dict(target_pc=0x4001c8, good=0x4001d0),
    ("M002", "C04"): dict(target_pc=0x4001f0, good=0x400224),
    ("M002", "C05"): dict(target_pc=0x40023c, good=0x40024c),
    ("M003", "C01"): dict(target_pc=0x40018c, good=0x400198, alt=0x4001a0),
    ("M003", "C02"): dict(target_pc=0x4001c0, good=0x4001cc, alt=0x400200),
    ("M003", "C03"): dict(target_pc=0x400220, good=0x40022c, alt=0x400234),
    ("M003", "C04"): dict(target_pc=0x400250, good=0x40025c, alt=0x400264),
    ("M003", "C05"): dict(target_pc=0x4002a0, good=0x4002b8, alt=0x4002ac),
    ("M004", "C01"): dict(target_pc=0x400154, good=0x400158, alt=0x400164, ret_pc=0x400160),
    ("M004", "C02"): dict(target_pc=0x400180, good=0x400184, alt=0x4001a0, ret_pc=0x400198),
    ("M004", "C03"): dict(target_pc=0x4001bc, good=0x4001c0, alt=0x4001c4, ret_pc=0),
    ("M004", "C04"): dict(target_pc=0x4001e0, good=0x4001e4, alt=0x400210, ret_pc=0x4001f8),
    ("M004", "C05"): dict(target_pc=0x400224, good=0x400228, alt=0x400234, ret_pc=0x400230),
    ("M005", "C01"): dict(target_pc=0x4001a8),
    ("M005", "C02"): dict(target_pc=0x4001a8),
    ("M005", "C03"): dict(target_pc=0x4001a8),
    ("M005", "C04"): dict(target_pc=0x4001a8),
    ("M005", "C05"): dict(target_pc=0x4001a8),
}


def hx(v):
    return v if isinstance(v, str) else hex(int(v))


def read_trace_jsonl(path):
    """Read a .jsonl or .jsonl.zst trace into a list of dicts."""
    p = Path(path)
    if p.suffix == ".zst":
        r = subprocess.run(["zstd", "-d", "-q", "-c", str(p)], capture_output=True, check=False)
        if r.returncode != 0:
            raise RuntimeError(f"zstd decompress failed: {path}")
        text = r.stdout.decode("utf-8", errors="replace")
    else:
        text = p.read_text(errors="replace")
    evs = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            evs.append(json.loads(line))
        except Exception as e:
            raise RuntimeError(f"JSONL parse error in {path}: {e}")
    return evs


def addr_for(model, context):
    a = dict(MODELS[model])
    a.update(CONTEXT_ADDRS.get((model, context), {}))
    return a


def validate_fetch_chain(evs, target_pc):
    """Strict causal chain for M001/M002/M003/M005 (consumption at target PC)."""
    tp = hx(target_pc)
    applied = [e for e in evs if e.get("type") == "eligible" and e.get("applied")]
    if not applied:
        return dict(fetch_consumed=False, status="NO_ELIGIBLE_APPLIED")
    inj = applied[0]
    S = inj.get("seq")
    preds = [e for e in evs if e.get("type") == "predict"
             and hx(e.get("pc")) == tp and e.get("seq") == S]
    if not preds:
        return dict(fetch_consumed=False, status="NO_PREDICT", seq=S)
    resolves = [e for e in evs if e.get("type") == "resolve_squash"
                and hx(e.get("pc")) == tp and e.get("seq") == S]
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
        if pred_target - 8 <= pc <= pred_target + 64:
            wrong.append(e)
    if not wrong:
        return dict(fetch_consumed=False, status="NO_WRONG_PATH_FETCH", seq=S,
                    pred_target=hex(pred_target), actual_pc=hex(actual_pc))
    redirects = [e for e in evs if e.get("type") == "fetch_squash"
                 and int(e.get("redirect_pc", "0x0"), 16) == actual_pc]
    commits = [e for e in evs if e.get("type") == "commit_retire"
               and hx(e.get("pc")) == tp and e.get("seq") == S]
    if not redirects:
        return dict(fetch_consumed=False, status="NO_REDIRECT", seq=S,
                    wrong_path_fetch_count=len(wrong))
    if not commits:
        return dict(fetch_consumed=False, status="NO_COMMIT", seq=S,
                    wrong_path_fetch_count=len(wrong))
    return dict(fetch_consumed=True, status="COMPLETE_CHAIN", seq=S,
                wrong_path_fetch_count=len(wrong), pred_target=hex(pred_target),
                actual_pc=hex(actual_pc))


def validate_fetch_chain_m004(evs, addr):
    """M004: injection at BL, consumption at paired RET (RAS pop ALT -> resolve GOOD)."""
    target_pc = hx(addr["target_pc"]); ret_pc = hx(addr["ret_pc"])
    good = hx(addr["good"]); alt = hx(addr["alt"])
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
    resolves = [e for e in evs if e.get("type") == "resolve_squash"
                and e.get("pc") == ret_pc and e.get("pred_target") == alt
                and e.get("actual_pc") == good]
    if not resolves:
        return dict(fetch_consumed=False, status="NO_RESOLVE", seq=S)
    r = resolves[0]
    R = r.get("seq")
    resolve_tick = r.get("tick", 0)
    alt_int = int(alt, 16); good_int = int(good, 16)
    wrong = [e for e in evs if e.get("type") == "fetch_inst_create"
             and (e.get("seq", 0) or 0) > (R or 0) and e.get("tick", 0) < resolve_tick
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


def validate_model(evs, model, context):
    addr = addr_for(model, context)
    if model == "M004" and addr.get("ret_pc"):
        return validate_fetch_chain_m004(evs, addr)
    return validate_fetch_chain(evs, addr["target_pc"])
