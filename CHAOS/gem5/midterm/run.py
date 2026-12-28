"""Launch one isolated ARM O3 run. No injection unless --inject is explicit."""
import argparse
import json
import os
from pathlib import Path
import subprocess

PREFIX = dict(Dispatch="DISP", Cache="CACHEFI", FPU="FI", IEX="IEX",
              IFU="IFU", RF_WB="RFWB", RNU="RNU")
UNITS = ["off", "BPU", "Cache", "Dispatch", "FPU", "IDU", "IEX", "IFU",
         "ISU", "RF_WB", "RNU", "ROB", "lsu", "mmu-final"]
HERE = Path(__file__).resolve().parent


def plan(unit, enable, pc, ordinal, model, out):
    """Translate the common selector to each original injection interface."""
    if enable and unit == "off":
        raise ValueError("select a unit before enabling injection")
    if ordinal < 1 or pc < 0:
        raise ValueError("ordinal must be positive and pc nonnegative")
    if unit == "off":
        return {}, {}
    trace = str(out / "events.jsonl")
    csv = str(out / "events.csv")
    if unit in PREFIX:
        p = PREFIX[unit]
        role = "fault" if enable else "count"
        env = dict(
            Dispatch=dict(ROLE=role, ORDINAL=ordinal, PC1=pc, TRACE=csv),
            RNU=dict(ROLE=role, ORDINAL=ordinal, PC=pc, TRACE=csv),
            RF_WB=dict(MODE=role, ORDINAL=ordinal, MARKER_PC=pc, TRACE=csv),
            Cache=dict(MODE="fault" if enable else "prescan", TARGET_PC=pc,
                       ORDINAL=ordinal, OUT=trace),
            FPU=dict(ENABLE=int(enable), COUNT_ONLY=int(not enable),
                     PC=pc, ORDINAL=ordinal, TRACE=trace),
        ).get(unit, dict(FAULT_ENABLED=int(enable), TARGET_PC=pc,
                         SELECTOR_MODE="ORDINAL", SELECT_ORDINAL=ordinal,
                         TRACE_FILE=trace))
        env["MODEL"] = {"IEX": "IEX-", "Cache": "CACHE-"}.get(unit, "") + model
        return {p + "_" + k: str(v) for k, v in env.items()}, {}
    if unit in ("BPU", "IDU"):
        params = dict(model=model, mutationEnabled=enable, targetOrdinal=ordinal,
                      traceFile=trace)
        params["targetPC" if unit == "IDU" else "targetBranchPC"] = pc
        return {}, {"CHAOS" + unit + "FI": params}
    common = dict(countOnly=not enable, eventsToSkip=ordinal - 1)
    if unit == "ROB":
        return {}, {"CHAOSROBFault": dict(common, model=model.lower(), targetPc=pc)}
    if unit == "ISU":
        modes = dict(M001="m001_ready_early_exact", M002="m002_wake_defer_4",
                     M003="m003_select_skip_one", M004="m004_fu_route")
        return {}, {"CHAOSIQ": dict(common, mode=modes[model], targetPc=pc,
                    probability=1.0, maxFaults=1, traceEnabled=True,
                    modelId="ISU-" + model, faultEnabled=enable)}
    if unit == "lsu":
        if model not in ("CHAOSLSQFwd", "CHAOSAddrPath", "CHAOSMD04",
                         "CHAOSLQ04", "CHAOSL1DForward"):
            raise ValueError("use the LSU SimObject name as model")
        if model in ("CHAOSMD04", "CHAOSLQ04", "CHAOSAddrPath"):
            del common["eventsToSkip"]
            common["lsuEventOrdinal" if model == "CHAOSAddrPath" else "eventOrdinal"] = ordinal
        return {}, {model: dict(common, maxFaults=1, probability=1.0, rngSeed=1)}
    if unit == "mmu-final":
        return {}, {"MMUPropagation": dict(mmuTrace=True, mmuFaultEnable=enable,
                    mmuFaultModel=model, mmuEligibleEventIndex=ordinal,
                    mmuTargetVa=pc, mmuM01Va=pc, mmuM02Va=pc)}
    raise ValueError(unit)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gem5", type=Path, default=HERE.parent / "build/ARM/gem5.opt")
    parser.add_argument("--cmd", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--unit", choices=UNITS, default="off")
    parser.add_argument("--platform", choices=("se", "baremetal"))
    parser.add_argument("--model")
    parser.add_argument("--pc", type=lambda s: int(s, 0), default=0)
    parser.add_argument("--ordinal", type=int, default=1)
    parser.add_argument("--inject", action="store_true")
    parser.add_argument("--params", type=json.loads, default={},
                        help="JSON object of model-specific parameters")
    a = parser.parse_args()
    platform = a.platform or ("baremetal" if a.unit == "mmu-final" else "se")
    if platform == "baremetal" and a.unit not in ("mmu-final", "off"):
        parser.error("baremetal is reserved for the MMU probe")
    if platform == "se" and a.unit == "mmu-final":
        parser.error("ARM SE bypasses hardware address translation")
    out = a.out.resolve()
    model = a.model or {"lsu": "CHAOSLSQFwd", "mmu-final": "M01"}.get(a.unit, "M001")
    env, obj = plan(a.unit, a.inject, a.pc, a.ordinal, model, out)
    if a.params:
        if not isinstance(a.params, dict) or a.unit == "off":
            parser.error("parameters require one unit and a JSON object")
        if obj:
            target = next(iter(obj.values()))
            for k, v in a.params.items():
                if k in target or k in {"cpu", "traceFile", "evtTraceFile"}:
                    parser.error("reserved parameter " + k)
                target[k] = v
        else:
            for k, v in a.params.items():
                key = PREFIX[a.unit] + "_" + k
                if key in env or not k.isidentifier() or not k.isupper():
                    parser.error("invalid or reserved parameter " + k)
                env[key] = str(v)
    clean = {k: v for k, v in os.environ.items()
             if not k.startswith(tuple(p + "_" for p in PREFIX.values()))}
    gem5, cmd = a.gem5.resolve(strict=True), a.cmd.resolve(strict=True)
    out.mkdir(parents=True, exist_ok=False)
    spec = dict(platform=platform, unit=a.unit, inject=a.inject, model=model, env=env, objects=obj,
                workload=str(cmd), gem5=str(gem5))
    config = out / "selection.json"
    config.write_text(json.dumps(spec, indent=2) + "\n")
    script = "mmu_fs.py" if platform == "baremetal" else "se.py"
    return subprocess.call([str(gem5), "--outdir=" + str(out), str(HERE / script),
                            str(config)], cwd=out, env={**clean, **env})


if __name__ == "__main__":
    raise SystemExit(main())
