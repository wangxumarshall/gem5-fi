#!/usr/bin/env python3
"""Midterm demo CLI. Run from any directory: python3 demo.py <command>."""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import paths  # noqa: E402
from catalog import catalog, get_model, get_unit, export_csv  # noqa: E402
from cases import CASES, ORDER  # noqa: E402
from reports import text as T  # noqa: E402
import runner  # noqa: E402


def _need_session(case_id, session=None):
    p = Path(session) if session else runner.latest_session(case_id)
    if p is None or not p.exists():
        raise SystemExit("未找到案例 %s 的运行结果，请先执行: "
                         "python3 demo.py run --case %s" % (case_id, case_id))
    return p


def cmd_overview(a):
    extra = []
    if paths.GEM5_BIN.exists():
        extra.append(("gem5 二进制", str(paths.GEM5_BIN)))
        extra.append(("gem5 SHA256", runner.sha256(paths.GEM5_BIN)[:16] + "..."))
    print(T.render_overview(extra))


def cmd_units(a):
    print(T.render_units())


def cmd_models(a):
    if a.unit and get_unit(a.unit) is None:
        raise SystemExit("未知单元: %s" % a.unit)
    print(T.render_models(a.unit))


def cmd_model(a):
    m = get_model(a.unit, a.model)
    if m is None:
        raise SystemExit("未找到模型: %s %s" % (a.unit, a.model))
    print(T.render_model_detail(m))


def cmd_cases(a):
    print(T.render_cases())


def cmd_run(a):
    if a.case not in CASES:
        raise SystemExit("未知案例: %s (可选: %s)" % (a.case, ", ".join(ORDER)))
    res = runner.run_case(a.case, repeats=a.repeats)
    sess = res["session"]
    print(T.render_job_header(CASES[a.case], res["run_meta"], [
        "[1/3] 无故障基线       (%s)" % (
            "PASS" if res["telemetry"]["phases"]["baseline"]["program"]
            ["normal_exit"] else "检查"),
        "[2/3] 对照实验         (注入次数=%d)" %
        res["telemetry"]["phases"]["control"]["injection"]
        ["actual_injection_count"],
        "[3/3] 故障注入         (注入次数=%d)" %
        res["telemetry"]["phases"]["inject-1"]["injection"]
        ["actual_injection_count"],
    ]))
    print()
    print(T.render_verdict(sess))


def cmd_telemetry(a):
    p = _need_session(a.case, a.session)
    print(T.render_telemetry(p, verbose=a.verbose))


def cmd_propagation(a):
    p = _need_session(a.case, a.session)
    print(T.render_propagation(p, verbose=a.verbose))


def cmd_compare(a):
    p = _need_session(a.case, a.session)
    print(T.render_compare(p))


def cmd_verdict(a):
    p = _need_session(a.case, a.session)
    print(T.render_verdict(p))


def cmd_repeats(a):
    p = _need_session(a.case, a.session)
    print(T.render_repeats(p))


def cmd_numeric(a):
    p = _need_session(a.case, a.session)
    print(T.render_numeric(p))


def cmd_consistency(a):
    p = _need_session(a.case, a.session)
    print(T.render_consistency(p))


def _all_sessions():
    rows = []
    for cid in ORDER:
        p = runner.latest_session(cid)
        if p and (p / "summary.csv").exists():
            import csv
            with (p / "summary.csv").open() as fh:
                for r in csv.DictReader(fh):
                    for k in ("injection_count",):
                        r[k] = int(r[k] or 0)
                    for k in ("propagated", "activated", "normal_exit",
                              "masked", "to_arch", "simulator_clean",
                              "checks_ok"):
                        r[k] = str(r[k]).lower() == "true"
                    rows.append(r)
    return rows


def cmd_results(a):
    rows = _all_sessions()
    print(T.render_results(rows))
    if getattr(a, "csv", None):
        import csv
        cols = ["case_id", "unit", "model", "workload", "verdict",
                "reference_value", "baseline_value", "control_value",
                "inject_value", "inject_values", "injection_count",
                "activated", "propagated", "to_arch", "masked",
                "masked_reason", "normal_exit", "alarm", "simulator_clean",
                "run_dir", "timestamp"]
        with a.csv.open("w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            for r in rows:
                w.writerow(r)


def cmd_run_all(a):
    repeat_map = {cid: CASES[cid]["repeats"] for cid in ORDER}
    if a.repeats is not None:
        repeat_map = {cid: a.repeats for cid in ORDER}
    for cid in ORDER:
        runner.run_case(cid, repeats=repeat_map[cid])
    print()
    cmd_results(a)


MODEL_BY_UNIT = {
    "BPU": "M002", "Cache": "M001", "Dispatch": "M003", "FPU": "M001",
    "IDU": "M001", "IEX": "M001", "IFU": "M001", "ISU": "M003",
    "RF_WB": "M001", "RNU": "M001", "ROB": "M001",
    "lsu": "M001", "mmu-final": "M08",
}


def cmd_smoke_all(a):
    import subprocess as sp
    import time
    import smoke
    from adapters import snapshot as take_snapshot
    stamp = time.strftime("%Y%m%d-%H%M%S")
    root = paths.RUNS_ROOT / "smoke" / stamp
    log = root.with_suffix(".log")
    root.parent.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-B", str(paths.MIDTERM / "smoke.py"), str(root)]
    with log.open("wb") as fh:
        code = sp.call(cmd, stdout=fh, stderr=sp.STDOUT)
    import validate_regression
    vmodel = dict(validate_regression.UNITS)
    rows = []
    for unit, model in MODEL_BY_UNIT.items():
        ctrl_dir = root / (unit + "-control")
        inj_dir = root / (unit + "-inject")
        c = (take_snapshot(ctrl_dir, root / (unit + "-control.log"))
             if ctrl_dir.exists() else None)
        i = (take_snapshot(inj_dir, root / (unit + "-inject.log"))
             if inj_dir.exists() else None)
        sel = json.loads((inj_dir / "selection.json").read_text()) \
            if (inj_dir / "selection.json").exists() else {}
        obj = next(iter(sel.get("objects", {}).values()), {})
        ordinal = obj.get("targetOrdinal", obj.get("mmuEligibleEventIndex"))
        ok = False
        try:
            ok, info = smoke.validate_run_evidence(
                inj_dir, unit, "inject", ordinal, vmodel[unit],
                control_dir=(root / "IDU-control") if unit == "IDU" else None)
        except Exception as exc:  # noqa: BLE001
            ok, info = False, {"errors": [str(exc)]}
        log_ok = True
        try:
            txt = (root / (unit + "-inject.log")).read_text(errors="replace")
            log_ok = not smoke_anomaly(txt)
        except OSError:
            log_ok = False
        rows.append(dict(
            unit=unit, model=model,
            control_inject=c["inject_count"] if c else "N/A",
            inject_inject=i["inject_count"] if i else "N/A",
            run_status="exit=%d" % code + (
                "" if (i and (i["output"]["normal_exit"] or
                              unit == "mmu-final")) else " (异常)"),
            evidence_status=("PASS" if ok and log_ok else
                             "FAIL: " + "; ".join(info.get("errors", []))[:60]),
        ))
    print(T.render_smoke(rows))
    print("\n烟雾测试目录: %s\n日志: %s" % (root, log))
    if code != 0:
        sys.exit("smoke.py 返回 %d" % code)


def smoke_anomaly(txt):
    import re
    return bool(re.search(r"panic|fatal|Traceback|SimException|"
                          r"assertion failed|SIGSEGV|Aborted", txt, re.I))


def cmd_analyze(a):
    from telemetry.analyze import analyze_single
    row, out_dir = analyze_single(Path(a.run_dir), Path(a.out_dir)
                                  if a.out_dir else None)
    print(T.render_verdict(out_dir))
    print("\n派生结果目录: %s" % out_dir)


def _pause(a, note="按回车继续..."):
    if a.pause and sys.stdin.isatty():
        try:
            input("\n" + note)
        except EOFError:
            pass


def cmd_showcase(a):
    live = a.live
    selected = a.case
    if live:
        print(T.col("yellow", ">>> 实时运行模式：将现场启动真实 gem5 仿真 <<<"))
        for cid in ORDER:
            reps = a.repeats if a.repeats is not None else 1
            runner.run_case(cid, repeats=reps, quiet=True)
            print("  [实时] %s 完成" % cid, flush=True)
    else:
        print(T.col("cyan", ">>> 历史结果回放模式：以下均为已完成的真实实验结果 <<<"))
    sessions = {}
    for cid in ORDER:
        p = runner.latest_session(cid)
        if p is None:
            raise SystemExit("缺少案例 %s 的历史结果；请先运行 run-all 或使用 "
                             "--live" % cid)
        sessions[cid] = p

    # Stage 1: platform + catalog
    print(T.render_overview())
    print()
    print(T.render_units())
    _pause(a)

    # Stage 2: model library + selected model detail
    print()
    print(T.render_models())
    print()
    sel_case = CASES[selected]
    m = get_model(sel_case["unit"], sel_case["model"])
    if m:
        print(T.render_model_detail(m))
    _pause(a)

    # Stage 3: selected case walkthrough
    sess_dir = sessions[selected]
    manifest = json.loads((sess_dir / "manifest.json").read_text())
    print()
    phases = [("baseline", "[1/3] 无故障基线"),
              ("control", "[2/3] 对照实验"),
              ("inject-1", "[3/3] 故障注入")]
    lines = []
    for ph, label in phases:
        info = manifest["phases"].get(ph, {})
        lines.append("%-14s 注入次数=%s  目录=%s" % (
            label, info.get("injection_count"), info.get("run_dir")))
    print(T.title("故障注入与遥测采集 (%s)" % sel_case["title"]))
    print("例：%s" % ("现场实时运行" if live else "已完成的真实实验结果（回放）"))
    print(T.table(["阶段", "信息"], [
        (lbl, ln.split(None, 1)[1] if " " in ln else ln)
        for lbl, ln in zip([p[1] for p in phases], lines)]))
    print()
    print(T.render_telemetry(sess_dir, verbose=a.verbose))
    _pause(a)
    print()
    print(T.render_compare(sess_dir))
    print()
    print(T.render_numeric(sess_dir))
    _pause(a)
    print()
    print(T.render_repeats(sess_dir))
    _pause(a)
    print()
    print(T.render_propagation(sess_dir, verbose=a.verbose))
    _pause(a)
    print()
    print(T.render_verdict(sess_dir))
    _pause(a)

    # Stage 4: all cases summary and SDC/Masked/Detected contrast
    print()
    rows = _all_sessions()
    print(T.render_results(rows))
    print()
    print(T.col("bold", "三种结果对比:"))
    for cid, label in (("iex", "SDC (IEX)"), ("idu", "SDC (IDU)"),
                       ("mmu", "SDC (MMU)"), ("idu-masked", "Masked (IDU squash)"),
                       ("mmu-masked", "Masked (MMU retry)"),
                       ("mmu-detected", "Detected (MMU m5_fail)")):
        v = json.loads((sessions[cid] / "verdict.json").read_text())
        print("  %-28s -> %s" % (label, v.get("classification")))


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    # allow global flags to appear after the subcommand
    for flag in ("--no-color",):
        if flag in argv:
            argv = [a for a in argv if a != flag]
            argv = [flag] + argv
    if "--save" in argv:
        i = argv.index("--save")
        if i + 1 < len(argv):
            val = argv[i + 1]
            argv = argv[:i] + argv[i + 2:]
            argv = ["--save", val] + argv
    parser = argparse.ArgumentParser(
        description="gem5-fi midterm demonstration system")
    parser.add_argument("--no-color", action="store_true")
    parser.add_argument("--save", type=Path,
                        help="save full terminal output to a text file")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("overview")
    sub.add_parser("units")
    p = sub.add_parser("models")
    p.add_argument("--unit")
    p = sub.add_parser("model")
    p.add_argument("--unit", required=True)
    p.add_argument("--model", required=True)
    sub.add_parser("cases")
    p = sub.add_parser("smoke-all")
    p = sub.add_parser("run")
    p.add_argument("--case", required=True)
    p.add_argument("--repeats", type=int)
    for name in ("telemetry", "propagation", "compare", "verdict",
                 "repeats", "numeric", "consistency"):
        p = sub.add_parser(name)
        p.add_argument("--case", required=True)
        p.add_argument("--session")
        if name in ("telemetry", "propagation"):
            p.add_argument("--verbose", action="store_true")
    p = sub.add_parser("results")
    p.add_argument("--csv", type=Path)
    p = sub.add_parser("run-all")
    p.add_argument("--repeats", type=int)
    p = sub.add_parser("analyze")
    p.add_argument("--run-dir", required=True)
    p.add_argument("--out-dir")
    p = sub.add_parser("showcase")
    p.add_argument("--case", default="idu", choices=ORDER)
    p.add_argument("--live", action="store_true")
    p.add_argument("--pause", action="store_true")
    p.add_argument("--verbose", action="store_true")
    p.add_argument("--repeats", type=int)
    p = sub.add_parser("export-catalog")
    p.add_argument("--out-dir", default=str(paths.RUNS_ROOT / "catalog"))
    a = parser.parse_args(argv)
    T.set_color(not a.no_color)

    if a.save:
        class _Tee:
            def __init__(self, stream, fh):
                self.stream, self.fh = stream, fh
            def write(self, data):
                self.stream.write(data)
                self.fh.write(data)
                return len(data)
            def flush(self):
                self.stream.flush()
                self.fh.flush()
        fh = a.save.open("w")
        sys.stdout = _Tee(sys.stdout, fh)

    table = {"overview": cmd_overview, "units": cmd_units,
             "models": cmd_models, "model": cmd_model, "cases": cmd_cases,
             "smoke-all": cmd_smoke_all, "run": cmd_run,
             "telemetry": cmd_telemetry, "propagation": cmd_propagation,
             "compare": cmd_compare, "verdict": cmd_verdict,
             "repeats": cmd_repeats, "numeric": cmd_numeric,
             "consistency": cmd_consistency,
             "results": cmd_results, "run-all": cmd_run_all,
             "analyze": cmd_analyze, "showcase": cmd_showcase}
    if a.cmd == "export-catalog":
        out = Path(a.out_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "MODEL_CATALOG.json").write_text(
            json.dumps(catalog(), indent=2, ensure_ascii=False) + "\n")
        export_csv(out / "MODEL_CATALOG.csv", out / "MODEL_COVERAGE.csv")
        from telemetry.coverage import export_coverage
        export_coverage(out / "TELEMETRY_COVERAGE.csv")
        print("catalog exported to", out)
        return 0
    table[a.cmd](a)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
