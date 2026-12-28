"""Strict MMU M08 evidence validation."""
from pathlib import Path
from evidence_validation import (
    PASS, FAIL, INCOMPLETE, _result, _status_of, as_int, as_addr,
    load_run_config, read_prop_events_strict, trace_integrity,
)


def by_id(rows):
    out = {}
    for row in rows:
        eid = as_int(row.get("event_id"))
        if eid is not None:
            out[eid] = row
    return out


def txn_match(row, act):
    for key in ("translation_id", "request_id"):
        if str(row.get(key, "")) != str(act.get(key, "")):
            return False
        if as_int(row.get(key)) is None:
            return False
    return True


def check_activation(rows, sel, ordinal, errors, info):
    acts = [r for r in rows if r.get("kind") == "mmu_fault_activate"]
    sums = [r for r in rows if r.get("kind") == "mmu_fault_summary"]
    info["activations"] = len(acts)
    info["summaries"] = len(sums)
    if len(acts) != 1:
        errors.append("activation count %d != 1" % len(acts))
        return None, None
    if len(sums) != 1:
        errors.append("summary count %d != 1" % len(sums))
        return None, None
    act, summary = acts[0], sums[0]
    fid = as_int(act.get("fault_id"))
    if fid is None or fid <= 0:
        errors.append("activation fault_id invalid")
    if act.get("fault_model") != sel.get("model"):
        errors.append("activation fault_model %r != selection model %r" % (
            act.get("fault_model"), sel.get("model")))
    if act.get("fault_site") != "mmu_translate_set_paddr":
        errors.append("activation fault_site %r unexpected" % act.get("fault_site"))
    if as_int(act.get("eligible_ordinal")) != ordinal:
        errors.append("activation eligible_ordinal %r != %r" % (
            act.get("eligible_ordinal"), ordinal))
    bad_pa = as_addr(act.get("pa"))
    if bad_pa is None:
        errors.append("activation pa invalid")
    obj = next(iter(sel.get("objects", {}).values()), {})
    target_va = as_int(obj.get("mmuTargetVa"))
    if target_va is not None and as_addr(act.get("va")) != target_va:
        errors.append("activation va %r != selection target VA %#x" % (
            act.get("va"), target_va))
    if act.get("outcome") != "activated":
        errors.append("activation outcome %r != activated" % act.get("outcome"))
    if as_int(summary.get("fault_id")) != fid:
        errors.append("summary fault_id %r != activation %r" % (
            summary.get("fault_id"), fid))
    if summary.get("fault_model") != sel.get("model"):
        errors.append("summary fault_model mismatch")
    info.update(activation_event=act.get("event_id"), summary_event=summary.get("event_id"),
                activation_pa=act.get("pa"), fault_id=fid)
    return act, summary


def find_corrupted(rows, act, bad_pa, errors):
    fid = as_int(act.get("fault_id"))
    act_id = as_int(act.get("event_id"))
    hits = [r for r in rows if r.get("kind") == "translation_result"
            and as_int(r.get("fault_id")) == fid
            and r.get("result_corrupted") == "1"
            and as_addr(r.get("pa")) == bad_pa
            and txn_match(r, act)]
    if len(hits) != 1:
        errors.append("corrupted translation_result count %d != 1" % len(hits))
        return None
    cr = hits[0]
    if as_int(cr.get("parent_event_id")) != act_id:
        errors.append("corrupted translation_result parent survives not activation")
    if as_addr(cr.get("va")) != as_addr(act.get("va")):
        errors.append("corrupted result va mismatch")
    return cr


def find_kind(rows, kind, parent, act, errors, label, **fields):
    fid = as_int(act.get("fault_id"))
    hits = [r for r in rows if r.get("kind") == kind
            and as_int(r.get("parent_event_id")) == as_int(parent.get("event_id"))
            and as_int(r.get("fault_id")) == fid
            and txn_match(r, act)]
    for key, want in fields.items():
        hits = [r for r in hits if r.get(key) == want]
    if len(hits) != 1:
        errors.append("%s count %d != 1" % (label, len(hits)))
        return None
    return hits[0]


def check_ref(ids, summary, key, want, errors, allow_zero=False):
    raw = summary.get(key)
    if raw in (None, "", "0") and allow_zero:
        return True
    eid = as_int(raw)
    if eid is None or eid not in ids:
        errors.append("summary %s=%r does not reference an existing event" % (
            key, raw))
        return False
    if want is not None and eid != want:
        errors.append("summary %s=%r != derived %r" % (key, raw, want))
        return False
    return True


def validate_consumed(rows, ids, act, summary, bad_pa, errors, info):
    fid = as_int(act.get("fault_id"))
    origin_seq = as_int(act.get("dyn_inst_seq"))
    cr = find_corrupted(rows, act, bad_pa, errors)
    if cr is None:
        return
    req = find_kind(rows, "lsu_request", cr, act, errors, "corrupted lsu_request",
                    result_corrupted="1")
    if req is None:
        return
    if as_addr(req.get("pa")) != bad_pa:
        errors.append("lsu_request pa %r != corrupted %#x" % (req.get("pa"), bad_pa))
    resp = find_kind(rows, "memory_response", req, act, errors,
                     "consuming memory_response", result_consumed="1")
    if resp is None:
        return
    if as_addr(resp.get("pa")) != bad_pa:
        errors.append("memory_response pa %r != corrupted %#x" % (
            resp.get("pa"), bad_pa))
    wb = find_kind(rows, "rf_writeback", resp, act, errors,
                   "consuming rf_writeback", result_consumed="1")
    if wb is None:
        return
    origin = find_kind(rows, "commit", wb, act, errors,
                       "corrupt-result origin commit", result_consumed="1")
    if origin is None:
        return
    if as_int(origin.get("dyn_inst_seq")) != origin_seq:
        errors.append("origin commit dyn_inst_seq %r != origin %r" % (
            origin.get("dyn_inst_seq"), origin_seq))
    cons = [r for r in rows if r.get("kind") == "consumer"
            and as_int(r.get("parent_event_id")) == as_int(wb.get("event_id"))
            and as_int(r.get("fault_id")) == fid
            and r.get("result_consumed") == "1"
            and as_int(r.get("dyn_inst_seq")) not in (None, origin_seq)]
    checked = []
    for c in cons:
        cseq = as_int(c.get("dyn_inst_seq"))
        if ("consumer_of=" + str(origin_seq)) not in str(c.get("field", "")):
            continue
        cm = [r for r in rows if r.get("kind") == "commit"
              and as_int(r.get("parent_event_id")) in (
                  as_int(wb.get("event_id")), as_int(c.get("event_id")))
              and as_int(r.get("dyn_inst_seq")) == cseq
              and as_int(r.get("fault_id")) == fid
              and r.get("result_consumed") == "1"]
        if len(cm) != 1:
            continue
        checked.append((c, cm[0]))
    info["result_consumers"] = len(checked)
    if not checked:
        errors.append("no consumer -> consumer commit chain")
        return
    info["consumer_verified"] = True
    info["consumer_event"] = checked[0][0].get("event_id")
    info["consumer_commit"] = checked[0][1].get("event_id")
    expected = {
        "outcome": "activated_consumed", "state_consumed": "0",
        "result_consumed": "1", "result_propagated": "1",
        "architectural_commit": "1", "masked_reason": "consumed",
    }
    for key, want in expected.items():
        if summary.get(key) != want:
            errors.append("summary %s=%r != expected %r" % (
                key, summary.get(key), want))
    counts = [as_int(summary.get(k)) for k in (
        "consumer_count", "result_consumer_count")]
    if counts[1] != len(checked) or counts[0] is None or counts[0] < len(checked):
        errors.append("summary consumer counts %r inconsistent with derived %d" % (
            counts, len(checked)))
    check_ref(ids, summary, "activation_event_id", as_int(act.get("event_id")),
              errors)
    check_ref(ids, summary, "corrupted_result_event_id", as_int(cr.get("event_id")),
              errors)
    check_ref(ids, summary, "clean_retry_event_id", None, errors, allow_zero=True)
    check_ref(ids, summary, "result_consumed_event_id", as_int(resp.get("event_id")),
              errors)
    check_ref(ids, summary, "architectural_commit_event_id",
              as_int(origin.get("event_id")), errors)
    for key in ("response_event_id", "writeback_event_id",
                "origin_commit_event_id"):
        raw = summary.get(key)
        if raw not in (None, "", "0") and as_int(raw) not in ids:
            errors.append("summary %s=%r does not reference an event" % (key, raw))
    for key in ("result_consumer_event_id", "consumer_commit_event_id"):
        raw = summary.get(key)
        if raw not in (None, "", "0") and as_int(raw) not in ids:
            errors.append("summary %s=%r does not reference an event" % (key, raw))
    clean_same = [r for r in rows if r.get("kind") == "translation_result"
                  and txn_match(r, act) and r.get("result_corrupted") == "0"
                  and (as_int(r.get("tick")) or 0) > (as_int(cr.get("tick")) or 0)]
    if clean_same:
        errors.append("consumed case unexpectedly has later clean retry result")


def validate_masked(rows, ids, act, summary, bad_pa, errors, info):
    fid = as_int(act.get("fault_id"))
    origin_seq = as_int(act.get("dyn_inst_seq"))
    cr = find_corrupted(rows, act, bad_pa, errors)
    if cr is None:
        return
    req = find_kind(rows, "lsu_request", cr, act, errors, "corrupted lsu_request",
                    result_corrupted="1")
    if req is None:
        return
    corr_tick = as_int(cr.get("tick")) or 0
    clean = [r for r in rows if r.get("kind") == "translation_result"
             and r.get("result_corrupted") == "0" and txn_match(r, act)
             and as_addr(r.get("pa")) not in (None, bad_pa)
             and as_addr(r.get("va")) == as_addr(act.get("va"))
             and (as_int(r.get("tick")) or 0) > corr_tick]
    if not clean:
        errors.append("missing clean retry translation_result")
        return
    clean_ids = {as_int(r.get("event_id")) for r in clean}
    ref = as_int(summary.get("clean_retry_event_id"))
    chosen = next((r for r in clean if as_int(r.get("event_id")) == ref), clean[0])
    clean_pa = as_addr(chosen.get("pa"))
    clean_id = as_int(chosen.get("event_id"))
    info.update(corrupted_result_event=cr.get("event_id"),
                clean_retry_event=chosen.get("event_id"),
                corrupted_pa=cr.get("pa"), clean_pa=chosen.get("pa"))
    req2 = [r for r in rows if r.get("kind") == "lsu_request"
            and as_int(r.get("parent_event_id")) == clean_id
            and r.get("result_corrupted") == "0"
            and as_addr(r.get("pa")) == clean_pa]
    if len(req2) != 1:
        errors.append("clean lsu_request count %d != 1" % len(req2))
        return
    resp = [r for r in rows if r.get("kind") == "memory_response"
            and as_int(r.get("parent_event_id")) == as_int(req2[0].get("event_id"))
            and txn_match(r, act) and as_addr(r.get("pa")) == clean_pa
            and r.get("result_consumed") == "0"]
    if len(resp) != 1:
        errors.append("clean memory_response count %d != 1" % len(resp))
        return
    wb = find_kind(rows, "rf_writeback", resp[0], act, errors,
                   "clean rf_writeback", result_consumed="0")
    if wb is None:
        return
    consumed = [r for r in rows if r.get("result_consumed") == "1"]
    if consumed:
        errors.append("masked case has result_consumed=1 events")
    origin = [r for r in rows if r.get("kind") == "commit"
              and as_int(r.get("dyn_inst_seq")) == origin_seq
              and as_int(r.get("fault_id")) == 0
              and r.get("result_consumed") == "0"]
    if not origin:
        errors.append("missing clean origin load commit")
        origin_id = None
    else:
        origin_id = as_int(origin[0].get("event_id"))
    expected = {
        "outcome": "activated_not_consumed", "state_consumed": "0",
        "result_consumed": "0", "result_propagated": "0",
        "architectural_commit": "0", "consumer_count": "0",
        "result_consumer_count": "0",
        "masked_reason": "clean_retry_overwrote_fault_result",
    }
    for key, want in expected.items():
        if summary.get(key) != want:
            errors.append("summary %s=%r != expected %r" % (
                key, summary.get(key), want))
    check_ref(ids, summary, "activation_event_id", as_int(act.get("event_id")),
              errors)
    check_ref(ids, summary, "corrupted_result_event_id", as_int(cr.get("event_id")),
              errors)
    check_ref(ids, summary, "clean_retry_event_id", clean_id, errors)
    for key in ("result_consumed_event_id", "architectural_commit_event_id",
                "commit_event_id", "consumer_commit_event_id",
                "result_consumer_event_id"):
        if summary.get(key) not in (None, "", "0"):
            errors.append("summary %s=%r should be zero in masked case" % (
                key, summary.get(key)))
    if origin_id is not None and summary.get("origin_commit_event_id") not in (
            None, "", "0"):
        check_ref(ids, summary, "origin_commit_event_id", origin_id, errors)
    for key in ("response_event_id", "writeback_event_id", "result_event_id"):
        raw = summary.get(key)
        if raw not in (None, "", "0"):
            eid = as_int(raw)
            if eid not in ids:
                errors.append("summary %s=%r references missing event" % (key, raw))
    if as_int(summary.get("result_event_id")) not in (
            None, clean_id, as_int(cr.get("event_id"))):
        errors.append("summary result_event_id does not reference translation result")


def validate_control(rows, errors, info):
    acts = [r for r in rows if r.get("kind") == "mmu_fault_activate"]
    sums = [r for r in rows if r.get("kind") == "mmu_fault_summary"]
    if acts or sums:
        errors.append("control trace has activation/summary events")
    if any(r.get("result_corrupted") == "1" for r in rows):
        errors.append("control trace has result_corrupted=1")
    if any(r.get("result_consumed") == "1" for r in rows):
        errors.append("control trace has result_consumed=1")
    kinds = {r.get("kind") for r in rows}
    for need in ("translation_result", "lsu_request", "memory_response",
                 "rf_writeback", "commit", "consumer"):
        if need not in kinds:
            errors.append("control trace missing kind %s" % need)
    info["kinds"] = len(kinds)


def validate_mmu(out, inject, ordinal):
    out = Path(out)
    info = {"ordinal": ordinal, "inject": bool(inject)}
    errors = []
    sel, cfg, st, errs = load_run_config(out)
    statuses = [st]
    errors.extend(errs)
    if sel is None:
        return _result(_status_of(statuses), errors, **info)
    info["model"] = sel.get("model")
    info["unit"] = sel.get("unit")
    if not inject and sel.get("unit") == "off" and not sel.get("objects"):
        info["baseline"] = True
        return _result(_status_of(statuses), errors, **info)
    if sel.get("unit") != "mmu-final":
        errors.append("selection unit %r != mmu-final" % sel.get("unit"))
    if bool(sel.get("inject")) != bool(inject):
        errors.append("selection inject %r != validator inject %r" % (
            sel.get("inject"), inject))
    path = out / "prop_evt.txt.gz"
    rows, pst, perr = read_prop_events_strict(path)
    statuses.append(pst)
    errors.extend(perr)
    if rows is None:
        return _result(_status_of(statuses), errors, **info)
    if pst != PASS:
        return _result(_status_of(statuses), errors, **info)
    integrity = trace_integrity(rows, label="MMU prop trace")
    if integrity:
        return _result(FAIL, errors + integrity, **info)
    ids = by_id(rows)
    if not inject:
        validate_control(rows, errors, info)
        if errors:
            return _result(FAIL, errors, **info)
        return _result(PASS, [], **info)
    act, summary = check_activation(rows, sel, ordinal, errors, info)
    if act is None:
        return _result(FAIL, errors, **info)
    bad_pa = as_addr(act.get("pa"))
    if bad_pa is None:
        return _result(FAIL, errors, **info)
    info["corrupted_result_flag"] = None
    if sel.get("model") != "M08":
        # Preserve compatibility for M01-M07: only identity/count checks.
        if summary.get("fault_id") != act.get("fault_id"):
            errors.append("M01-M07 summary fault_id mismatch")
        if errors:
            return _result(FAIL, errors, **info)
        return _result(PASS, [], **info)
    if as_int(summary.get("fault_id")) != as_int(act.get("fault_id")):
        errors.append("summary fault_id mismatch")
    if ordinal == 1:
        validate_masked(rows, ids, act, summary, bad_pa, errors, info)
    else:
        validate_consumed(rows, ids, act, summary, bad_pa, errors, info)
    if errors:
        return _result(FAIL, errors, **info)
    return _result(PASS, [], **info)






