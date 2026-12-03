#!/usr/bin/env python3
"""Shared helpers for the R3 evidence builder."""
import hashlib
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "evidence_R3")
MANIFEST = os.path.join(ROOT, "workloads", "build", "manifest.json")
VERSIONS = [("legacy", os.path.join(ROOT, "results")),
            ("R2", os.path.join(ROOT, "results_R2")),
            ("R3", os.path.join(ROOT, "results_R3"))]
CTXS = ["C01", "C02", "C03", "C04", "C05"]
TIMINGS = ["T01", "T02", "T03"]
MODELS = ["CACHE-M001", "CACHE-M002", "CACHE-M003",
          "CACHE-M004", "CACHE-M005", "CACHE-M006"]
TRUE, FALSE, UNKNOWN, NA = "TRUE", "FALSE", "UNKNOWN", "N/A"

INJECT_EVENTS = {
    "CACHE-M001": ("m001_inject",),
    "CACHE-M002": ("m002_inject",),
    "CACHE-M003": ("m003_inject",),
    "CACHE-M004": ("m004_inject",),
    "CACHE-M005": ("m005_inject_skip",),
    "CACHE-M006": ("m006_inject",),
}


def sha256(path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""):
                h.update(b)
    except OSError:
        return ""
    return h.hexdigest()


def hexint(v, default=0):
    try:
        if isinstance(v, str):
            return int(v, 16)
        return int(v)
    except (TypeError, ValueError):
        return default


def line_of(v):
    if v in (None, ""):
        return None
    return hexint(v) & ~63


def load_jsonl(path):
    out = []
    if not path or not os.path.exists(path):
        return out
    with open(path, errors="replace") as f:
        for line in f:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return out


def load_json(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def run_oracle(run):
    """Guest-visible oracle from stdout, cross-checked with run_summary."""
    o = None
    p = os.path.join(run["path"], "stdout.txt")
    if os.path.exists(p):
        t = open(p, errors="replace").read()
        vals = re.findall(r"^[0-9a-f]{16}$", t, re.M)
        if vals:
            o = vals[-1]
        m = re.findall(r"^M005_SUM=([0-9a-f]{16})$", t, re.M)
        if m:
            o = m[-1]
    summ = next((e for e in run.get("events", [])
                 if e.get("Event") == "run_summary"), None)
    if summ and summ.get("Oracle") not in (None, ""):
        o = str(summ.get("Oracle"))
    return o


def discover():
    runs = []
    for version, base in VERSIONS:
        for kind, sub in (("control", "controls"), ("fault", "faults")):
            d = os.path.join(base, sub)
            if not os.path.isdir(d):
                continue
            for name in sorted(os.listdir(d)):
                path = os.path.join(d, name)
                meta_p = os.path.join(path, "meta.json")
                if not os.path.isdir(path) or not os.path.exists(meta_p):
                    continue
                meta = load_json(meta_p)
                tr = os.path.join(path, "trace.jsonl")
                ev = load_jsonl(tr)
                sid = None
                for e in ev:
                    if e.get("SampleRunID"):
                        sid = e["SampleRunID"]
                        break
                if not sid:
                    sid = "%s-%s" % (name, version)
                runs.append(dict(Version=version, Kind=kind,
                                 ModelID=meta.get("model"),
                                 ContextID=meta.get("context"),
                                 TimingID=meta.get("timing", "CTRL"),
                                 path=path, meta=meta, events=ev,
                                 trace=tr, SampleRunID=sid,
                                 returncode=meta.get("returncode"),
                                 timeout=meta.get("timeout"),
                                 elf_sha256=meta.get("elf_sha256", ""),
                                 config_sha256=meta.get("config_sha256", ""),
                                 gem5_sha256=meta.get("gem5_sha256", "")))
    for r in runs:
        r["oracle"] = run_oracle(r)
    return runs


def control_oracle_map(runs):
    out = {}
    for r in runs:
        if r["Kind"] != "control":
            continue
        out[((r["ModelID"], r["ContextID"]), r["Version"])] = (
            r["oracle"], r["SampleRunID"])
    return out


def pick_control(cmap, model, ctx, version):
    order = [version] + [v for v, _ in reversed(VERSIONS) if v != version]
    for v in order:
        key = ((model, ctx), v)
        if key in cmap:
            val, sid = cmap[key]
            return val, sid, v
    return None, None, None


def load_symbols():
    man = load_json(MANIFEST) if os.path.exists(MANIFEST) else []
    return {(r["ModelID"], r["ContextID"]): r for r in man}


def syms_for(man, model, ctx):
    rec = man.get((model, ctx)) if man else None
    return (rec or {}).get("symbols", {}), (rec or {}).get("meta", {}), rec


def eid(e):
    return e.get("EventID") if e else None


def by_event(events, name):
    return [e for e in events if e.get("Event") == name]


def after(events, inj, inclusive=True):
    if not inj:
        return []
    t = inj.get("Tick", 0)
    i = inj.get("EventID", 0)
    return [e for e in events
            if (e.get("Tick", 0) > t or
                (inclusive and e.get("Tick", 0) == t))
            and e.get("EventID", 0) != i]


def find_injection(events, model):
    names = INJECT_EVENTS.get(model, ())
    cands = [e for e in events if e.get("Event") in names
             and e.get("applied") == 1]
    if not cands:
        cands = [e for e in events if e.get("Event") in names]
    if not cands:
        return None
    return sorted(cands, key=lambda e: e.get("EventID", 0))[0]


def actual_ordinal(events, inj):
    if not inj:
        return None
    pe = next((e for e in events
               if e.get("EventID") == inj.get("ParentEventID")), None)
    if pe and pe.get("eligible") == 1:
        return pe.get("Ordinal")
    return None


def bit_of(v, bit):
    return (hexint(v) >> (bit & 7)) & 1


def byte_at(ev, off):
    """Byte at packet offset off from data_hex/data64, else None."""
    h = ev.get("data_hex")
    if h and len(h) >= 2 * (off + 1):
        try:
            return int(h[2 * off:2 * off + 2], 16)
        except ValueError:
            return None
    d = ev.get("data64")
    if d not in (None, ""):
        n = hexint(d)
        if 0 <= off < 8:
            return (n >> (8 * off)) & 0xff
    return None


def stage(state, rule, events=None, **kw):
    d = {"state": state, "rule": rule,
         "events": [eid(e) for e in (events or []) if e]}
    d.update({k: v for k, v in kw.items() if v is not None})
    return d


def event_brief(ev):
    if not ev:
        return None
    keep = ("EventID", "Event", "Tick", "PA", "line_epoch", "DynInstSeqNum",
            "pc", "disasm", "RequestID", "PacketID", "applied", "eligible",
            "Ordinal", "target_byte", "target_byte_in_pkt",
            "target_byte_value", "data64", "new", "dest_phys_reg",
            "src_phys_reg", "src_value", "same_generation",
            "inject_epoch", "line_is_fault", "Cache", "cmd")
    return {k: ev.get(k) for k in keep if ev.get(k) not in (None, "", 0,
                                                           -1)}
