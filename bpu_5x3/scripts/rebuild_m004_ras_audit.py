#!/usr/bin/env python3
"""
rebuild_m004_ras_audit.py (v5.2) — self-contained M004 RAS all-12 identity audit.

Completely rebuilds `M004_RAS_All12_Identity_Audit_v5_2.{json,csv}` from the
authoritative traces ONLY. Reads from the final package's `03_raw_data/faults/`
by default (override with --raw-data-dir); supports `.jsonl` and `.jsonl.zst`.

Identity fields are strictly separated and never conflated:
  * trace_line_no      : 1-based physical line number in the decompressed JSONL.
  * history_id         : sidecar RAS-operation identity (round-5 sidecar only).
  * dyninst_seq (`*_seq`) : gem5 DynInstSeqNum.
  * push_id / paired_push_id / restored_push_id : RAS entry observation identity.
  * ras_commit / commit_retire are kept distinct (history commit vs retirement).

Audit rule per sample: injected push unique; paired_push_id == injected_push_id;
popped_target == ALT; final RET dyninst_seq == resolve seq == commit_retire seq;
resolve actual_pc == GOOD; RET retired. For C05 with a speculative pop, the chain
speculative-pop -> restore -> final-pop must additionally hold.
"""
import argparse, csv, json, subprocess
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
PACKAGE_ROOT = SCRIPT_DIR.parent.parent
DEFAULT_RAW = str(PACKAGE_ROOT / "03_raw_data" / "faults")
DEFAULT_OUT = str(PACKAGE_ROOT / "05_validation")

# Frozen per-context M004 symbols (from the final ELF disassembly; unchanged v5).
CTX = {
    "C01": dict(ret_pc=0x400160, good=0x400158, alt=0x400164),
    "C02": dict(ret_pc=0x400198, good=0x400184, alt=0x4001a0),
    "C04": dict(ret_pc=0x4001f8, good=0x4001e4, alt=0x400210),
    "C05": dict(ret_pc=0x400230, good=0x400228, alt=0x400234),
}
SAMPLE_NAMES = ([f"BPU-M004-C0{c}-{t}-F" for c in "124" for t in ("T01", "T02", "T03")]
                + [f"BPU-M004-C05-{t}-F-R5" for t in ("T01", "T02", "T03")])


def hx(v):
    return v if isinstance(v, str) else hex(int(v))


def read_lines(path):
    """Return decompressed text lines with a 1-based line_no attached."""
    p = Path(path)
    if not p.exists():
        return None, "TRACE_MISSING"
    if p.suffix == ".zst":
        r = subprocess.run(["zstd", "-d", "-q", "-c", str(p)],
                           capture_output=True, check=False)
        if r.returncode != 0:
            return None, "ZSTD_DECOMPRESS_FAIL"
        text = r.stdout.decode("utf-8", errors="replace")
    else:
        text = p.read_text(errors="replace")
    evs = []
    for i, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            d = json.loads(line)
        except Exception:
            return None, f"JSONL_PARSE_FAIL@line{i}"
        d["trace_line_no"] = i
        evs.append(d)
    if not evs:
        return None, "EMPTY_TRACE"
    return evs, "OK"


def find_run(raw_dir, name):
    """Resolve a sample directory name supporting .jsonl / .jsonl.zst."""
    d = Path(raw_dir) / name
    if not d.exists():
        return None
    for fn in ("bpu_trace.jsonl.zst", "bpu_trace.jsonl"):
        if (d / fn).exists():
            return d / fn
    return None


def audit(raw_dir, name):
    tf = find_run(raw_dir, name)
    if tf is None:
        return dict(run=name, present=False, status="TRACE_MISSING")
    evs, err = read_lines(tf)
    if evs is None:
        return dict(run=name, present=False, status=err)
    m = name.split("-")[1]  # M00X
    ctx = name.split("-")[2]  # C0X
    ret_pc = hx(CTX[ctx]["ret_pc"]); good = hx(CTX[ctx]["good"]); alt = hx(CTX[ctx]["alt"])

    pushes = [e for e in evs if e.get("type") == "ras_push"]
    pops = [e for e in evs if e.get("type") == "ras_pop"]
    restores = [e for e in evs if e.get("type") == "ras_restore"]
    commits = [e for e in evs if e.get("type") == "ras_commit"]

    injected = [p for p in pushes if p.get("stored_return") == alt]
    if len(injected) == 0:
        return dict(run=name, present=True, status="NO_INJECTED_PUSH")
    if len(injected) > 1:
        return dict(run=name, present=True, status="MULTIPLE_INJECTED_PUSH",
                    injected_push_ids=[p.get("push_id") for p in injected])
    inj = injected[0]
    inj_id = inj.get("push_id")

    pops_of = [p for p in pops if p.get("paired_push_id") == inj_id]
    commit_hist = {c.get("history_id"): c for c in commits if c.get("operation") == "pop"}
    restore_hist = {r.get("history_id"): r for r in restores if r.get("operation") == "pop"}

    speculative = [p for p in pops_of if p.get("history_id") in restore_hist]
    final = [p for p in pops_of if p.get("history_id") in commit_hist]
    if not final:
        if pops_of:
            final = [sorted(pops_of, key=lambda e: e.get("seq", 0))[-1]]
            speculative = sorted(pops_of, key=lambda e: e.get("seq", 0))[:-1]
    if not final:
        return dict(run=name, present=True, status="NO_FINAL_POP", injected_push_id=inj_id)

    fp = final[0]
    R = fp.get("seq")
    resolves = [e for e in evs if e.get("type") == "resolve_squash"
                and e.get("pc") == ret_pc and e.get("seq") == R and e.get("pred_target") == alt]
    resolve = resolves[0] if resolves else None
    ret_commits = [e for e in evs if e.get("type") == "commit_retire"
                   and e.get("pc") == ret_pc and e.get("seq") == R]
    commit = ret_commits[0] if ret_commits else None
    ras_commit = next((c for c in commits if c.get("history_id") == fp.get("history_id")
                       and c.get("operation") == "pop"), None)

    spec = speculative[0] if speculative else None
    restore = next((r for r in restores
                    if spec is not None and r.get("history_id") == spec.get("history_id")
                    and r.get("restored_push_id") == inj_id), None)

    identity_ok = bool(resolve and commit
                       and fp.get("seq") == resolve.get("seq") == commit.get("seq")
                       and fp.get("popped_target") == alt
                       and resolve.get("actual_pc") == good)
    restore_ok = (not speculative) or restore is not None

    # native depth (from trace) + divergence classification.
    # native usedEntries overcount +1 via speculative empty-pop+restore is
    # evidenced by a `ret` predict with provider=NoTarget/pred_taken=False on an
    # empty RAS (see BPU_RAS_Native_Sidecar_Divergence_Analysis_v5_2.md).
    n_div = sum(1 for e in evs if e.get("type") == "ras_sidecar_divergence")
    empty_pop_ev = any(e.get("type") == "predict" and e.get("pc") == ret_pc
                       and e.get("provider") == "NoTarget" and e.get("pred_taken") is False
                       for e in evs)
    div_class = ("EMPTY_RAS_RETURN_NO_TARGET"
                 if (n_div > 0 or empty_pop_ev) else "NONE")

    rec = dict(
        run=name, present=True,
        status="FULL_PAIRED" if (identity_ok and restore_ok) else "NOT_FULL_PAIRED",
        context=ctx,
        injected_push_trace_line_no=inj.get("trace_line_no"),
        injected_push_history_id=inj.get("history_id"),
        injected_push_dyninst_seq=inj.get("seq"),
        injected_push_id=inj_id,
        injected_stored_return=inj.get("stored_return"),
        speculative_pop_trace_line_no=(spec.get("trace_line_no") if spec else None),
        speculative_pop_history_id=(spec.get("history_id") if spec else None),
        speculative_pop_dyninst_seq=(spec.get("seq") if spec else None),
        restore_trace_line_no=(restore.get("trace_line_no") if restore else None),
        restore_history_id=(restore.get("history_id") if restore else None),
        restored_push_id=(restore.get("restored_push_id") if restore else None),
        final_paired_pop_trace_line_no=fp.get("trace_line_no"),
        final_paired_pop_history_id=fp.get("history_id"),
        final_paired_ret_dyninst_seq=fp.get("seq"),
        final_popped_target=fp.get("popped_target"),
        final_ret_resolve_trace_line_no=(resolve.get("trace_line_no") if resolve else None),
        final_ret_resolve_dyninst_seq=(resolve.get("seq") if resolve else None),
        actual_resolved_target=(resolve.get("actual_pc") if resolve else None),
        final_ret_ras_commit_trace_line_no=(ras_commit.get("trace_line_no") if ras_commit else None),
        final_ret_commit_trace_line_no=(commit.get("trace_line_no") if commit else None),
        final_ret_commit_dyninst_seq=(commit.get("seq") if commit else None),
        final_ret_committed=(commit.get("mispredict") is not None if commit else False),
        native_depth_after_injected_push=inj.get("depth"),
        sidecar_depth_after_injected_push=inj.get("sidecar_depth"),
        divergence_classification=div_class,
        identity_ok=identity_ok, restore_ok=restore_ok,
    )
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-data-dir", default=DEFAULT_RAW)
    ap.add_argument("--out-dir", default=DEFAULT_OUT)
    args = ap.parse_args()

    rows = [audit(args.raw_data_dir, n) for n in SAMPLE_NAMES]
    out = Path(args.out_dir); out.mkdir(parents=True, exist_ok=True)
    with open(out / "M004_RAS_All12_Identity_Audit_v5_2_1.json", "w") as f:
        json.dump(dict(samples=rows, count=len(rows),
                       full_paired=sum(1 for r in rows if r["status"] == "FULL_PAIRED")),
                  f, indent=2)
    fields = [k for k in rows[0].keys() if k not in ("identity_ok", "restore_ok")]
    with open(out / "M004_RAS_All12_Identity_Audit_v5_2_1.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader(); w.writerows(rows)

    ok = sum(1 for r in rows if r["status"] == "FULL_PAIRED")
    print(f"M004 samples={len(rows)} FULL_PAIRED={ok}")
    for r in rows:
        print(f"  {r['run']}: {r['status']} div={r.get('divergence_classification')} "
              f"inj_line={r.get('injected_push_trace_line_no')} spec_seq={r.get('speculative_pop_dyninst_seq')} "
              f"final_ret_seq={r.get('final_paired_ret_dyninst_seq')} actual={r.get('actual_resolved_target')}")


if __name__ == "__main__":
    main()