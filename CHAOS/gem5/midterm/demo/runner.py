"""Run baseline/control/inject experiments for demo cases."""
import hashlib
import json
import subprocess as sp
import sys
import time
from pathlib import Path

import paths
from adapters import snapshot as take_snapshot
from cases import CASES, host_reference
from telemetry.analyze import analyze_session

WORKLOAD_FILES = {"iex_demo": "iex_demo.S", "idu_demo": "idu_demo.S",
                  "mmu_demo": "mmu_demo.S", "probe": "probe.S",
                  "mmu_orig": "mmu.S"}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def ensure_workload(case):
    paths.ensure_runs_root()
    key = case["workload_key"]
    src = paths.WORKLOAD_DIR / WORKLOAD_FILES[key]
    if not src.exists():
        src = paths.MIDTERM / WORKLOAD_FILES[key]
    out = paths.WORKSPACE / key
    out.parent.mkdir(parents=True, exist_ok=True)
    stamp = out.with_suffix(".src.sha256")
    need = (not out.exists()) or (not stamp.exists()) or \
        stamp.read_text().strip() != sha256(src)
    if need:
        tmp = out.with_name(key + ".tmp")
        cmd = ["gcc", "-nostdlib", "-static"]
        if case["platform"] == "baremetal":
            cmd += ["-Wl,-Ttext=0x80010000,--build-id=none"]
        cmd += ["-o", str(tmp), str(src)]
        sp.run(cmd, check=True)
        tmp.replace(out)
        stamp.write_text(sha256(src) + "\n")
    syms_txt = sp.check_output(["nm", "-n", str(out)], text=True)
    syms = {}
    for line in syms_txt.splitlines():
        f = line.split()
        if len(f) == 3:
            try:
                syms[f[2]] = int(f[0], 16)
            except ValueError:
                pass
    return out, syms, sha256(out), str(src)


def build_cmd(case, workload, target, ordinal, inject, params, out_dir):
    cmd = [sys.executable, str(paths.RUN_PY), "--out", str(out_dir),
           "--cmd", str(workload), "--platform", case["platform"]]
    if case["unit"] != "off":
        cmd += ["--unit", case["unit"], "--model", case["model"],
                "--pc", hex(target), "--ordinal", str(ordinal),
                "--params", json.dumps(params)]
    if inject:
        cmd.append("--inject")
    return cmd


def _invoke(cmd, log_path, timeout=180):
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    with log_path.open("wb") as fh:
        proc = sp.Popen(cmd, stdout=fh, stderr=sp.STDOUT,
                        start_new_session=True)
        try:
            code = proc.wait(timeout=timeout)
        except sp.TimeoutExpired:
            import os
            try:
                os.killpg(proc.pid, 9)
            except ProcessLookupError:
                pass
            proc.wait()
            code = 124
    return code, time.time() - t0


def calibrate_ordinal(case, ctrl_snap, target):
    rows = ctrl_snap["rows"]
    if case["unit"] == "IDU":
        for r in rows:
            if r.get("type") == "eligible_retired" and \
                    r.get("retired") is True:
                return int(r["eligible_ordinal"]), int(r.get("seq") or 0)
        return None, None
    if case["unit"] == "mmu-final":
        children = {}
        for r in rows:
            children.setdefault(r.get("parent_event_id"), []).append(r)
        def has_desc(eid, kind):
            stack, seen = [eid], set()
            while stack:
                x = stack.pop()
                if x in seen:
                    continue
                seen.add(x)
                for c in children.get(x, []):
                    if c.get("kind") == kind:
                        return True
                    if c.get("kind") == "translation_result":
                        continue  # a re-translation is a separate event
                    stack.append(c.get("event_id"))
            return False
        trs = [r for r in rows if r.get("kind") == "translation_result"
               and str(r.get("va", "")).lower().lstrip("0x") ==
               format(target, "x")]
        for i, tr in enumerate(trs, 1):
            if has_desc(tr.get("event_id"), "memory_response"):
                return i, int(tr.get("dyn_inst_seq") or 0)
        return None, None
    return case.get("ordinal"), None


def run_case(case_id, repeats=None, session_root=None, timeout=180,
             quiet=False):
    case = dict(CASES[case_id])
    case["expected_value"] = host_reference(case_id)
    if repeats is not None:
        case["repeats"] = repeats
    paths.ensure_runs_root()
    base = Path(session_root) if session_root else \
        paths.RUNS_ROOT / "cases" / case_id
    stamp = time.strftime("%Y%m%d-%H%M%S")
    session = base / stamp
    n = 1
    while session.exists():
        session = base / ("%s-%d" % (stamp, n))
        n += 1
    session.mkdir(parents=True)
    logs = session / "logs"
    logs.mkdir()
    workload, syms, wsha, wsrc = ensure_workload(case)
    target = syms[case["target_label"]]
    started = now_iso()
    t_start = time.time()
    commands = []

    def do_phase(name, use_case, inject, ordinal):
        out_dir = session / name
        log_path = logs / (name + ".log")
        params = dict(case["params"]) if use_case else {}
        cmd = build_cmd(case if use_case else dict(case, unit="off"),
                        workload, target, ordinal, inject, params, out_dir)
        code, dur = _invoke(cmd, log_path, timeout=timeout)
        commands.append({"phase": name, "cmd": cmd, "exit": code,
                         "duration_s": round(dur, 3)})
        return out_dir, log_path, code

    do_phase("baseline", False, False, 1)
    do_phase("control", True, False, 1)
    ctrl_snap = take_snapshot(session / "control", logs / "control.log")
    if case["ordinal"] is None:
        ordinal, cal_seq = calibrate_ordinal(case, ctrl_snap, target)
        if ordinal is None:
            ordinal = 1
    else:
        ordinal, cal_seq = case["ordinal"], None
    inject_dirs = []
    for i in range(1, case["repeats"] + 1):
        d, lg, code = do_phase("inject-%d" % i, True, True, ordinal)
        inject_dirs.append(d)
    finished = now_iso()
    git_commit = sp.check_output(["git", "rev-parse", "HEAD"], text=True,
                                 cwd=str(paths.REPO)).strip()
    run_meta = {
        "run_id": "%s-%s" % (case_id, stamp),
        "case_id": case_id,
        "git_commit": git_commit,
        "gem5_sha256": sha256(paths.GEM5_BIN),
        "workload_path": str(workload),
        "workload_src": wsrc,
        "workload_sha256": wsha,
        "target_addr": target,
        "ordinal": ordinal,
        "calibrated_seq": cal_seq,
        "params": case["params"],
        "planned_repeats": case["repeats"],
        "write_manifest": True,
        "seed": "deterministic",
        "started": started,
        "finished": finished,
        "duration_seconds": round(time.time() - t_start, 3),
        "commands": commands,
        "logs": {"baseline": str(logs / "baseline.log"),
                 "control": str(logs / "control.log"),
                 **{"inject-%d" % i: str(logs / ("inject-%d.log" % i))
                    for i in range(1, case["repeats"] + 1)}},
        "platform": case["platform"],
    }
    dirs = {"baseline": session / "baseline", "control": session / "control",
            "inject": inject_dirs}
    row, manifest, telemetry, chains = analyze_session(
        case, session, dirs, run_meta)
    _update_index(case_id, session, row)
    if not quiet:
        print("run_case %s -> %s (%s)" % (
            case_id, row["verdict"], session), flush=True)
    return dict(row=row, session=session, manifest=manifest,
                telemetry=telemetry, chains=chains, run_meta=run_meta)


def _update_index(case_id, session, row):
    idx = {}
    if paths.INDEX.exists():
        try:
            idx = json.loads(paths.INDEX.read_text())
        except ValueError:
            idx = {}
    cases = idx.setdefault("cases", {})
    hist = cases.setdefault(case_id, {}).setdefault("history", [])
    hist.append({"session": str(session), "verdict": row["verdict"],
                 "timestamp": row["timestamp"]})
    cases[case_id]["latest"] = str(session)
    cases[case_id]["verdict"] = row["verdict"]
    cases[case_id]["timestamp"] = row["timestamp"]
    paths.INDEX.write_text(json.dumps(idx, indent=2, ensure_ascii=False) + "\n")


def latest_session(case_id):
    if paths.INDEX.exists():
        try:
            idx = json.loads(paths.INDEX.read_text())
            p = idx.get("cases", {}).get(case_id, {}).get("latest")
            if p and Path(p).exists():
                return Path(p)
        except ValueError:
            pass
    base = paths.RUNS_ROOT / "cases" / case_id
    if base.exists():
        dirs = sorted([d for d in base.iterdir() if d.is_dir()],
                      key=lambda d: d.name)
        if dirs:
            return dirs[-1]
    return None
