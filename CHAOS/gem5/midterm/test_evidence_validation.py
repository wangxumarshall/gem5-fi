"""Automated positive/negative tests for midterm evidence validation.

Every negative case copies a valid evidence fixture into an independent
directory and breaks exactly one condition, then requires the validator to
reject it (FAIL or INCOMPLETE).  Positive cases require PASS.
"""
import argparse
import copy
import csv
import gzip
import json
from pathlib import Path
import shlex
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import smoke  # noqa: E402
from evidence_validation import PASS, FAIL, INCOMPLETE  # noqa: E402

KEEP = {"selection.json", "config.json", "audit.json"}


def clone(src, dst):
    dst.mkdir(parents=True, exist_ok=False)
    for path in src.iterdir():
        if not path.is_file():
            continue
        if path.name in KEEP or path.name.endswith((".jsonl", ".csv", ".gz", ".log")):
            shutil.copy2(path, dst / path.name)


def clone_runs(root, specs):
    base = Path(tempfile.mkdtemp(prefix="case-", dir=root))
    for name in specs:
        clone(Path(SOURCE) / name, base / name)
    return base


def jload(path):
    return [json.loads(l) for l in Path(path).read_text().splitlines()
            if l.strip()]


def jsave(path, rows):
    Path(path).write_text("".join(json.dumps(r) + "\n" for r in rows))


def pload(path):
    headers, rows = [], []
    with gzip.open(path, "rt") as stream:
        for line in stream:
            if not line.startswith("PROP-EVT:"):
                headers.append(line)
                continue
            row = {}
            for token in shlex.split(line[len("PROP-EVT:"):]):
                if "=" in token:
                    k, v = token.split("=", 1)
                    row[k] = v
            rows.append(row)
    return headers, rows


def psave(path, headers, rows):
    with gzip.open(path, "wt") as stream:
        for line in headers:
            stream.write(line)
        for row in rows:
            stream.write("PROP-EVT: " + " ".join(
                "%s=%s" % (k, v) for k, v in row.items()) + "\n")


def idu_paths(base, masked=False):
    ctrl = base / "IDU-control" / "events.jsonl"
    inj = base / "IDU-ord1-masked" / "events.jsonl" if masked else \
        base / "IDU-inject" / "events.jsonl"
    return ctrl, inj


def idu_validate(base, masked=False, ordinal=2):
    ctrl, inj = idu_paths(base, masked)
    return smoke.validate_idu(ctrl, inj, ordinal, masked=masked)


def idu_rows(base, masked=False):
    _, inj = idu_paths(base, masked)
    return jload(inj), inj


def idu_find(rows, kind, **fields):
    for row in rows:
        if row.get("type") != kind:
            continue
        if all(row.get(k) == v for k, v in fields.items()):
            return row
    raise AssertionError("missing %s %r" % (kind, fields))


def idu_ctx(rows, masked=False, ordinal=2):
    inj = idu_find(rows, "inject")
    elig = next(r for r in rows if r.get("type") == "eligible"
                and r.get("event_id") == inj.get("parent_event_id"))
    ib = next(r for r in rows if r.get("type") == "inst_built"
              and r.get("parent_event_id") == inj.get("event_id"))
    seq = ib.get("seq")
    return inj, elig, ib, seq


def idu_mutate(base, func, masked=False):
    rows, path = idu_rows(base, masked)
    _CURRENT_INJ_PATH[0] = str(path)
    func(rows)
    jsave(path, rows)


def mmu_path(base, run):
    return base / run / "prop_evt.txt.gz"


def mmu_validate(base, run="mmu-final-inject", inject=True, ordinal=2):
    return smoke.validate_mmu(base / run, inject, ordinal)


def mmu_mutate(base, func, run="mmu-final-inject"):
    path = mmu_path(base, run)
    headers, rows = pload(path)
    func(rows)
    psave(path, headers, rows)


def mmu_ctx(rows):
    act = next(r for r in rows if r.get("kind") == "mmu_fault_activate")
    fid = act.get("fault_id")
    cr = next(r for r in rows if r.get("kind") == "translation_result"
              and r.get("fault_id") == fid and r.get("result_corrupted") == "1")
    req = next(r for r in rows if r.get("kind") == "lsu_request"
               and r.get("fault_id") == fid and r.get("result_corrupted") == "1")
    resp = next(r for r in rows if r.get("kind") == "memory_response"
                and r.get("fault_id") == fid and r.get("result_consumed") == "1")
    wb = next(r for r in rows if r.get("kind") == "rf_writeback"
              and r.get("fault_id") == fid and r.get("result_consumed") == "1")
    origin = next(r for r in rows if r.get("kind") == "commit"
                  and r.get("fault_id") == fid and r.get("result_consumed") == "1"
                  and r.get("dyn_inst_seq") == act.get("dyn_inst_seq"))
    cons = next(r for r in rows if r.get("kind") == "consumer"
                and r.get("result_consumed") == "1")
    cseq = cons.get("dyn_inst_seq")
    ccommit = next(r for r in rows if r.get("kind") == "commit"
                   and r.get("fault_id") == fid
                   and r.get("result_consumed") == "1"
                   and r.get("dyn_inst_seq") == cseq)
    summ = next(r for r in rows if r.get("kind") == "mmu_fault_summary")
    return dict(act=act, cr=cr, req=req, resp=resp, wb=wb, origin=origin,
                cons=cons, ccommit=ccommit, summary=summ)


def remove_row(rows, row):
    rows.remove(row)


def new_id(rows, key="event_id"):
    vals = [int(r.get(key, 0)) for r in rows if str(r.get(key, "")).isdigit()]
    return str(max(vals + [0]) + 1)


def mmu_masked_ctx(rows):
    act = next(r for r in rows if r.get("kind") == "mmu_fault_activate")
    fid = act.get("fault_id")
    cr = next(r for r in rows if r.get("kind") == "translation_result"
              and r.get("fault_id") == fid and r.get("result_corrupted") == "1")
    tick = int(cr.get("tick", 0))
    clean = next(r for r in rows if r.get("kind") == "translation_result"
                 and r.get("result_corrupted") == "0"
                 and int(r.get("tick", 0)) > tick)
    summ = next(r for r in rows if r.get("kind") == "mmu_fault_summary")
    return dict(act=act, cr=cr, clean=clean, summary=summ)


TESTS = []


def add(test_id, group, source, mutation, fn, expected_ok=False,
        expected_statuses=(FAIL, INCOMPLETE), runs=None):
    TESTS.append(dict(id=test_id, group=group, source=source,
                      mutation=mutation, fn=fn, expected_ok=expected_ok,
                      expected_statuses=expected_statuses, runs=runs))


def idu_neg(test_id, group, desc, mut, masked=False, ordinal=2):
    runs = ["IDU-control", "IDU-ord1-masked" if masked else "IDU-inject"]
    def fn(base):
        idu_mutate(base, mut, masked)
        return idu_validate(base, masked, ordinal)
    add(test_id, group, "IDU-ord1-masked" if masked else "IDU-inject",
        desc, fn, runs=runs)


def idu_direct_consumers(rows, inj):
    pid = inj.get("event_id")
    return [r for r in rows if r.get("type") == "consumer_rename"
            and r.get("parent_event_id") == pid
            and r.get("taint_parent_event") == pid]


def m_del_consumer_retire(rows):
    rows[:] = [r for r in rows if r.get("type") != "consumer_retire"]


def m_del_inject(rows):
    rows[:] = [r for r in rows if r.get("type") != "inject"]


def m_del_inst_built(rows):
    rows[:] = [r for r in rows if r.get("type") != "inst_built"]


def m_del_retire(rows):
    rows[:] = [r for r in rows if not (r.get("type") == "retire"
                                       and r.get("is_target") is True)]


def m_del_eligible_retired(rows, ordinal=2):
    rows[:] = [r for r in rows if not (r.get("type") == "eligible_retired"
                                       and r.get("eligible_ordinal") == ordinal)]


def m_change_seq(rows):
    inj, elig, ib, seq = idu_ctx(rows)
    for r in rows:
        if r.get("seq") == seq and r.get("type") in (
                "inst_built", "eligible_built", "eligible_qualified",
                "rename_target", "retire", "eligible_retired"):
            r["seq"] = seq + 1


def m_break_consumer_parent(rows):
    inj, _, _, _ = idu_ctx(rows)
    for r in idu_direct_consumers(rows, inj):
        r["parent_event_id"] = 0
        r["taint_parent_event"] = 0


def m_change_consumer_phys(rows):
    inj, _, _, _ = idu_ctx(rows)
    for cr in idu_direct_consumers(rows, inj):
        slot = cr["consumer_src_slot"]
        wrong = int(cr["consumer_src_phys"]) + 7
        cr["consumer_src_phys"] = wrong
        cr["src%d_phys" % slot] = wrong
        for cre in rows:
            if cre.get("type") == "consumer_retire" and \
                    cre.get("parent_event_id") == cr["event_id"] and \
                    cre.get("seq") == cr["seq"]:
                cre["src%d_phys" % slot] = wrong


def m_change_consumer_value(rows):
    inj, _, _, _ = idu_ctx(rows)
    for cr in idu_direct_consumers(rows, inj):
        slot = cr["consumer_src_slot"]
        wrong = int(cr["src%d_value" % slot]) + 1
        cr["src%d_value" % slot] = wrong
        for cre in rows:
            if cre.get("type") == "consumer_retire" and \
                    cre.get("parent_event_id") == cr["event_id"] and \
                    cre.get("seq") == cr["seq"]:
                cre["src%d_value" % slot] = wrong


def m_unrelated_consumer_retire(rows):
    inj, elig, _, _ = idu_ctx(rows)
    keep = [r for r in rows if r.get("type") != "consumer_retire"]
    fake = copy.deepcopy(elig)
    fake.update(type="consumer_retire", event_id=int(new_id(rows)),
                seq=int(elig.get("event_id")) + 10000, retired=True,
                src0_value=12345, src0_arch=99, src0_phys=7,
                dst0_value=12345)
    rows[:] = keep + [fake]


def m_normal_retire_value(rows):
    _, inj_path = idu_rows_from(rows)
    ctrl = jload(Path(inj_path).parent.parent / "IDU-control" / "events.jsonl")
    normal = next(r["dst0_value"] for r in ctrl
                  if r.get("type") == "eligible_retired"
                  and r.get("eligible_ordinal") == 2)
    for r in rows:
        if r.get("type") == "eligible_retired" and r.get("eligible_ordinal") == 2:
            r["dst0_value"] = normal
        if r.get("type") == "retire" and r.get("is_target") is True:
            r["dst0_value"] = normal


def idu_rows_from(rows):
    return rows, _CURRENT_INJ_PATH[0]


_CURRENT_INJ_PATH = [""]


def m_dup_inject_unique(rows):
    inj = copy.deepcopy(idu_find(rows, "inject"))
    inj["event_id"] = int(new_id(rows))
    rows.append(inj)


def m_actual_leaf_add(rows):
    idu_find(rows, "inject")["actual_leaf"] = "add"


def m_missing_leaf(rows):
    idu_find(rows, "inject").pop("actual_leaf", None)


def m_bad_parent_ref(rows):
    idu_find(rows, "inst_built")["parent_event_id"] = 999999


NEG_IDU = [
    ("N01", "Codex", "delete all IDU consumer_retire events",
     m_del_consumer_retire, False, 2),
    ("N04", "IDU", "delete inject event", m_del_inject, False, 2),
    ("N05", "IDU", "delete inst_built event", m_del_inst_built, False, 2),
    ("N06", "IDU", "delete target retire event", m_del_retire, False, 2),
    ("N07", "IDU", "delete target eligible_retired event",
     m_del_eligible_retired, False, 2),
    ("N08", "IDU", "shift target dynamic instruction seq", m_change_seq, False, 2),
    ("N09", "IDU", "break consumer parent/taint association",
     m_break_consumer_parent, False, 2),
    ("N10", "IDU", "change consumer physical source register",
     m_change_consumer_phys, False, 2),
    ("N11", "IDU", "change consumer actual read value",
     m_change_consumer_value, False, 2),
    ("N12", "IDU", "replace real consumer commit with unrelated commit",
     m_unrelated_consumer_retire, False, 2),
    ("N13", "IDU", "replace faulty committed value with normal value",
     m_normal_retire_value, False, 2),
    ("N14", "IDU", "duplicate inject event with unique event_id",
     m_dup_inject_unique, False, 2),
    ("N15", "IDU", "change faulty decode leaf to add",
     m_actual_leaf_add, False, 2),
]
for tid, grp, desc, mut, mk, od in NEG_IDU:
    idu_neg(tid, grp, desc, mut, masked=mk, ordinal=od)


def mmu_neg(test_id, group, desc, mut, run="mmu-final-inject",
            inject=True, ordinal=2):
    def fn(base):
        mmu_mutate(base, mut, run)
        return mmu_validate(base, run, inject, ordinal)
    add(test_id, group, run, desc, fn, runs=[run])


def mmu_del(kind, **cond):
    def mut(rows):
        c = mmu_ctx(rows)
        wanted = {}
        for sel in cond.values():
            wanted.update(sel(c))
        target = next(r for r in rows if r.get("kind") == kind
                      and all(r.get(k) == v for k, v in wanted.items()))
        rows.remove(target)
    return mut


mmu_neg("N16", "MMU", "delete corrupted translation_result event",
        mmu_del("translation_result", cr=lambda c: {
            "event_id": c["cr"]["event_id"]}))
mmu_neg("N17", "MMU", "delete corrupted lsu_request event",
        mmu_del("lsu_request", req=lambda c: {"event_id": c["req"]["event_id"]}))
mmu_neg("N18", "MMU", "delete consuming memory_response event",
        mmu_del("memory_response", resp=lambda c: {
            "event_id": c["resp"]["event_id"]}))
mmu_neg("N19", "MMU", "delete consuming rf_writeback event",
        mmu_del("rf_writeback", wb=lambda c: {"event_id": c["wb"]["event_id"]}))
mmu_neg("N20", "MMU", "delete origin load commit event",
        mmu_del("commit", origin=lambda c: {
            "event_id": c["origin"]["event_id"]}))
mmu_neg("N21", "MMU", "delete consumer event",
        mmu_del("consumer", cons=lambda c: {"event_id": c["cons"]["event_id"]}))
mmu_neg("N22", "MMU", "delete consumer commit event",
        mmu_del("commit", cc=lambda c: {"event_id": c["ccommit"]["event_id"]}))


def m_mmu_field(kind, field, value, select):
    def mut(rows):
        c = mmu_ctx(rows)
        row = next(r for r in rows if r.get("kind") == kind
                   and r.get("event_id") == c[select]["event_id"])
        row[field] = value(c) if callable(value) else value
    return mut


mmu_neg("N23", "MMU", "change lsu_request physical address",
        m_mmu_field("lsu_request", "pa",
                    lambda c: "%x" % (int(c["act"]["pa"], 16) ^ 0x40), "req"))
mmu_neg("N24", "MMU", "change memory_response physical address",
        m_mmu_field("memory_response", "pa",
                    lambda c: "%x" % (int(c["act"]["pa"], 16) ^ 0x40), "resp"))
mmu_neg("N25", "MMU", "break fault_id association on corrupted result",
        m_mmu_field("translation_result", "fault_id", "0", "cr"))
mmu_neg("N26", "MMU", "break translation_id association on lsu_request",
        m_mmu_field("lsu_request", "translation_id", "99", "req"))
mmu_neg("N27", "MMU", "break consumer_of association",
        m_mmu_field("consumer", "field", "consumer_of=99", "cons"))


def m_mmu_del_kinds(kinds):
    def mut(rows):
        rows[:] = [r for r in rows if r.get("kind") not in kinds]
    return mut


mmu_neg("N02", "Codex", "delete MMU lsu_request, rf_writeback, consumer events",
        m_mmu_del_kinds({"lsu_request", "rf_writeback", "consumer"}))


def fn_n03(base):
    (base / "mmu-final-control" / "prop_evt.txt.gz").unlink()
    return mmu_validate(base, "mmu-final-control", False, 2)


add("N03", "Codex", "mmu-final-control",
    "delete control prop_evt.txt.gz", fn_n03, runs=["mmu-final-control"])


def m_mmu_del_summary(rows):
    c = mmu_ctx(rows)
    rows.remove(c["summary"])


mmu_neg("N28", "MMU", "delete mmu_fault_summary", m_mmu_del_summary)


def m_mmu_summary_contradict(rows):
    s = mmu_ctx(rows)["summary"]
    s["outcome"] = "activated_not_consumed"
    s["result_consumed"] = "0"
    s["result_propagated"] = "0"
    s["architectural_commit"] = "0"


mmu_neg("N29", "MMU", "make summary contradict raw consumed events",
        m_mmu_summary_contradict)


def m_mmu_summary_bad_ref(rows):
    c = mmu_ctx(rows)
    c["summary"]["architectural_commit_event_id"] = c["ccommit"]["event_id"]


mmu_neg("N30", "MMU", "point summary architectural commit at consumer commit",
        m_mmu_summary_bad_ref)


def m_mmu_bad_field(rows):
    c = mmu_ctx(rows)
    for r in rows:
        if r.get("event_id") == c["resp"]["event_id"]:
            r.pop("pa", None)


mmu_neg("N45", "MMU", "remove memory_response pa field", m_mmu_bad_field)


def m_mmu_dup_activation(rows):
    act = copy.deepcopy(next(r for r in rows
                             if r.get("kind") == "mmu_fault_activate"))
    act["event_id"] = new_id(rows)
    rows.append(act)


mmu_neg("N44", "MMU", "duplicate mmu_fault_activate event",
        m_mmu_dup_activation)


def mmu_mask_neg(test_id, desc, mut):
    run = "mmu-final-ord1-masked"
    def fn(base):
        path = mmu_path(base, run)
        headers, rows = pload(path)
        mut(rows)
        psave(path, headers, rows)
        return mmu_validate(base, run, True, 1)
    add(test_id, "MMU", run, desc, fn, runs=[run])


def m_del_clean_retry(rows):
    c = mmu_masked_ctx(rows)
    rows.remove(c["clean"])


def m_mark_masked_consumed(rows):
    s = mmu_masked_ctx(rows)["summary"]
    s.update(outcome="activated_consumed", result_consumed="1",
             result_propagated="1", architectural_commit="1",
             consumer_count="1", result_consumer_count="1",
             masked_reason="consumed")


mmu_mask_neg("N31", "delete clean retry translation_result", m_del_clean_retry)
mmu_mask_neg("N32", "mark masked case as consumed in summary",
             m_mark_masked_consumed)


def fn_n46(base):
    header, rows = pload(mmu_path(base, "mmu-final-control"))
    _, inj = pload(mmu_path(base, "mmu-final-inject"))
    act = copy.deepcopy(next(r for r in inj
                             if r.get("kind") == "mmu_fault_activate"))
    act["event_id"] = new_id(rows)
    rows.append(act)
    psave(mmu_path(base, "mmu-final-control"), header, rows)
    return mmu_validate(base, "mmu-final-control", False, 2)


add("N46", "MMU", "mmu-final-control",
    "append injection activation to control trace", fn_n46,
    runs=["mmu-final-control", "mmu-final-inject"])


def fn_n33(base):
    (base / "IDU-inject" / "events.jsonl").write_bytes(b"")
    return idu_validate(base)


add("N33", "Integrity", "IDU-inject", "empty trace file", fn_n33,
    runs=["IDU-control", "IDU-inject"])


def fn_n34(base):
    (base / "mmu-final-inject" / "prop_evt.txt.gz").write_bytes(b"not gzip")
    return mmu_validate(base)


add("N34", "Integrity", "mmu-final-inject", "corrupt gzip trace", fn_n34,
    runs=["mmu-final-inject"])


def fn_n35(base):
    p = base / "IDU-inject" / "events.jsonl"
    data = p.read_bytes()
    p.write_bytes(data[:max(1, len(data) // 2)])
    return idu_validate(base)


add("N35", "Integrity", "IDU-inject", "truncate trace mid-record", fn_n35,
    runs=["IDU-control", "IDU-inject"])


def fn_n36(base):
    p = base / "IDU-inject" / "events.jsonl"
    lines = p.read_text().splitlines()
    lines[1] = "{bad json"
    p.write_text("\n".join(lines) + "\n")
    return idu_validate(base)


add("N36", "Integrity", "IDU-inject", "corrupt one JSON record", fn_n36,
    runs=["IDU-control", "IDU-inject"])


def fn_n37(base):
    def mut(rows):
        rows[1]["event_id"] = rows[0]["event_id"]
    idu_mutate(base, mut)
    return idu_validate(base)


add("N37", "Integrity", "IDU-inject", "duplicate event_id", fn_n37,
    runs=["IDU-control", "IDU-inject"])


def fn_n38(base):
    (base / "IDU-inject" / "selection.json").unlink()
    return idu_validate(base)


add("N38", "Integrity", "IDU-inject", "delete selection.json", fn_n38,
    runs=["IDU-control", "IDU-inject"])


def fn_n38b(base):
    (base / "IDU-inject" / "config.json").unlink()
    return idu_validate(base)


add("N38b", "Integrity", "IDU-inject", "delete config.json", fn_n38b,
    runs=["IDU-control", "IDU-inject"])


def fn_n39(base):
    ctrl = base / "IDU-control" / "events.jsonl"
    rows = jload(ctrl)
    inj = copy.deepcopy(idu_find(jload(base / "IDU-inject" / "events.jsonl"),
                                 "inject"))
    inj["event_id"] = int(new_id(rows))
    rows.append(inj)
    jsave(ctrl, rows)
    return idu_validate(base)


add("N39", "Integrity", "IDU-control", "control trace contains inject event",
    fn_n39, runs=["IDU-control", "IDU-inject"])


def fn_n40(base):
    p = base / "IDU-inject" / "selection.json"
    sel = json.loads(p.read_text())
    sel["model"] = "M002"
    p.write_text(json.dumps(sel, indent=2) + "\n")
    return idu_validate(base)


add("N40", "Integrity", "IDU-inject", "selection model mismatch (M002)",
    fn_n40, runs=["IDU-control", "IDU-inject"])


def fn_n41(base):
    idu_mutate(base, m_missing_leaf)
    return idu_validate(base)


add("N41", "Integrity", "IDU-inject", "missing actual_leaf field", fn_n41,
    runs=["IDU-control", "IDU-inject"])


def fn_n42(base):
    idu_mutate(base, m_bad_parent_ref)
    return idu_validate(base)


add("N42", "Integrity", "IDU-inject", "event references unknown parent id",
    fn_n42, runs=["IDU-control", "IDU-inject"])


def fn_n43(base):
    shutil.copy2(base / "BPU-control" / "events.jsonl",
                 base / "BPU-inject" / "events.jsonl")
    return smoke.validate_run_evidence(base / "BPU-inject", "BPU", "inject",
                                       None, "M002")


add("N43", "Integrity", "BPU-inject",
    "inject group trace has zero injections", fn_n43,
    runs=["BPU-control", "BPU-inject"])


def fn_n47(base):
    p = base / "BPU-inject" / "events.jsonl"
    rows = jload(p)
    row = next(r for r in rows
               if r.get("type") == "eligible" and r.get("applied") is True)
    rows.append(copy.deepcopy(row))
    jsave(p, rows)
    return smoke.validate_run_evidence(base / "BPU-inject", "BPU", "inject",
                                       None, "M002")


add("N47", "Integrity", "BPU-inject",
    "single-injection config produces multiple applied events", fn_n47,
    runs=["BPU-control", "BPU-inject"])


def pos(test_id, desc, fn, runs):
    add(test_id, "Positive", ",".join(runs), desc, fn, expected_ok=True,
        expected_statuses=(PASS,), runs=runs)


pos("P01", "IDU normal propagation",
    lambda b: idu_validate(b, False, 2), ["IDU-control", "IDU-inject"])
pos("P02", "IDU ordinal=1 masked",
    lambda b: idu_validate(b, True, 1), ["IDU-control", "IDU-ord1-masked"])
pos("P03", "MMU control trace validity",
    lambda b: mmu_validate(b, "mmu-final-control", False, 2),
    ["mmu-final-control"])
pos("P04", "MMU M08 consumed chain",
    lambda b: mmu_validate(b, "mmu-final-inject", True, 2),
    ["mmu-final-inject"])
pos("P05", "MMU M08 clean-retry masked",
    lambda b: mmu_validate(b, "mmu-final-ord1-masked", True, 1),
    ["mmu-final-ord1-masked"])
pos("P06", "MMU pure baseline without trace",
    lambda b: mmu_validate(b, "mmu-final-baseline", False, 2),
    ["mmu-final-baseline"])
pos("P07", "BPU control",
    lambda b: smoke.validate_run_evidence(b / "BPU-control", "BPU",
                                          "control", None, "M002"),
    ["BPU-control"])
pos("P08", "BPU inject",
    lambda b: smoke.validate_run_evidence(b / "BPU-inject", "BPU",
                                          "inject", None, "M002"),
    ["BPU-inject"])
pos("P09", "lsu inject",
    lambda b: smoke.validate_run_evidence(b / "lsu-inject", "lsu",
                                          "inject", None, "CHAOSLSQFwd"),
    ["lsu-inject"])
pos("P10", "Dispatch control",
    lambda b: smoke.validate_run_evidence(b / "Dispatch-control", "Dispatch",
                                          "control", None, "M003"),
    ["Dispatch-control"])


SOURCE = None
WORK = None


def main(argv=None):
    global SOURCE, WORK
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=HERE.parents[3] /
                        "regression" / "full-1")
    parser.add_argument("--csv", type=Path)
    parser.add_argument("--work-dir", type=Path)
    args = parser.parse_args(argv)
    SOURCE = args.source.resolve()
    if not SOURCE.is_dir():
        sys.exit("source evidence directory not found: %s" % SOURCE)
    WORK = args.work_dir.resolve() if args.work_dir else Path(
        tempfile.mkdtemp(prefix="midterm-evidence-tests-"))
    WORK.mkdir(parents=True, exist_ok=True)
    results = []
    for test in TESTS:
        base = clone_runs(WORK, test["runs"])
        try:
            ok, info = test["fn"](base)
        except Exception as exc:  # harness must surface, never hide
            ok, info = False, {"status": "EXCEPTION", "errors": [repr(exc)],
                               "fixture": str(base)}
        status = info.get("status", "UNKNOWN") if isinstance(info, dict) else "UNKNOWN"
        conform = (ok == test["expected_ok"] and
                   status in test["expected_statuses"])
        results.append(dict(
            test_id=test["id"], group=test["group"],
            source_evidence=test["source"], mutation=test["mutation"],
            expected="REJECT" if not test["expected_ok"] else "PASS",
            actual_status=status, actual_ok=ok,
            errors="; ".join(info.get("errors", [])) if isinstance(info, dict) else "",
            conforms="YES" if conform else "NO", fixture=str(base)))
        print("%-5s %-10s expected=%-6s actual=%-10s %s" % (
            test["id"], test["group"],
            "PASS" if test["expected_ok"] else "REJECT",
            status, "OK" if conform else "MISMATCH"), flush=True)
    cols = ["test_id", "group", "source_evidence", "mutation", "expected",
            "actual_status", "actual_ok", "errors", "conforms", "fixture"]
    if args.csv:
        args.csv.parent.mkdir(parents=True, exist_ok=True)
        with args.csv.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=cols)
            writer.writeheader()
            writer.writerows(results)
    bad = [r for r in results if r["conforms"] != "YES"]
    print("TOTAL", len(results), "CONFORM", len(results) - len(bad),
          "MISMATCH", len(bad), "WORK", WORK, flush=True)
    if bad:
        sys.exit("Test expectation mismatch: " +
                 ", ".join(r["test_id"] for r in bad))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
