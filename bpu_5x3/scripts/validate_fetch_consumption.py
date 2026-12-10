#!/usr/bin/env python3
"""
validate_fetch_consumption.py (v5.2.1) — self-contained 72-fault fetch-consumption
audit. Reads ONLY the authoritative traces from --raw-data-dir (the final package's
03_raw_data/faults), supports .jsonl and .jsonl.zst, and does NOT access round3 /
round4 temporary directories or any server absolute path.

Final 72 valid faults:
  * 57 round-3 non-C05: M001/M002/M003/M005 x C01-C04 x T01/T02/T03 (48)
                        + M004 x C01/C02/C04 x T01/T02/T03 (9)
  * 15 round-4/5 C05: M001/M002/M003/M005 x C05 (12, round-4) + M004-C05-R5 (3, round-5)

M004 uses the dedicated BL-push -> RET-pop -> resolve -> commit chain; the other
models use the target-PC strict causal chain. A trace that cannot establish the
full chain is TRACE_INCOMPLETE (never force-passed).
"""
import argparse, csv, json
from pathlib import Path

import bpu_trace_validation as V

MODELS = ["M001", "M002", "M003", "M004", "M005"]
NON_C05 = {"M004": ["C01", "C02", "C04"]}


def valid_sample_names():
    names = []
    for m in MODELS:
        for c in NON_C05.get(m, ["C01", "C02", "C03", "C04"]):
            for t in ["T01", "T02", "T03"]:
                names.append((f"BPU-{m}-{c}-{t}-F", m, c, "round3"))
        for t in ["T01", "T02", "T03"]:
            sfx = "-R5" if m == "M004" else ""
            src = "round5" if m == "M004" else "round4"
            names.append((f"BPU-{m}-C05-{t}-F{sfx}", m, "C05", src))
    return names


def find_trace(raw_dir, name):
    d = Path(raw_dir) / name
    if not d.exists():
        return None
    for fn in ("bpu_trace.jsonl.zst", "bpu_trace.jsonl"):
        if (d / fn).exists():
            return d / fn
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-data-dir", required=True)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()
    out = Path(args.out_dir); out.mkdir(parents=True, exist_ok=True)

    rows = []
    for name, m, c, src in valid_sample_names():
        tf = find_trace(args.raw_data_dir, name)
        if tf is None:
            rows.append(dict(fault_run=name, model=m, context=c, source=src,
                             fetch_consumed=False, status="TRACE_MISSING"))
            continue
        try:
            evs = V.read_trace_jsonl(tf)
        except Exception as e:
            rows.append(dict(fault_run=name, model=m, context=c, source=src,
                             fetch_consumed=False, status=f"PARSE_ERROR:{e}"))
            continue
        res = V.validate_model(evs, m, c)
        rec = dict(fault_run=name, model=m, context=c, source=src,
                   fetch_consumed=res["fetch_consumed"], status=res["status"])
        for k in ("seq", "ret_seq", "wrong_path_fetch_count", "pred_target", "actual_pc"):
            if k in res:
                rec[k] = res[k]
        rows.append(rec)

    ok = sum(1 for r in rows if r["fetch_consumed"])
    inc = sum(1 for r in rows if not r["fetch_consumed"])
    with open(out / "fetch_consumption_validation_all72.json", "w") as f:
        json.dump(dict(rows=rows, valid_count=len(rows), complete_chain=ok,
                       trace_incomplete=inc), f, indent=2)
    fields = ["fault_run", "model", "context", "source", "fetch_consumed",
              "status", "seq", "ret_seq", "wrong_path_fetch_count",
              "pred_target", "actual_pc"]
    with open(out / "fetch_consumption_validation_all72.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader(); w.writerows(rows)

    from collections import Counter
    print(f"valid faults={len(rows)} COMPLETE_CHAIN={ok} TRACE_INCOMPLETE={inc}")
    print(f"status histogram: {dict(Counter(r['status'] for r in rows))}")
    for r in rows:
        if not r["fetch_consumed"]:
            print("  NON-PASS:", r["fault_run"], r["status"])


if __name__ == "__main__":
    main()