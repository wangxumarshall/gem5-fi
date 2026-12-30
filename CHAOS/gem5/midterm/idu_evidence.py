"""Strict IDU M001 evidence validation."""
from pathlib import Path
from evidence_validation import (
    PASS, FAIL, INCOMPLETE, _result, _status_of, as_int, load_run_config,
    read_jsonl_strict, trace_integrity,
)


def reg_values(row):
    values = {}
    n = as_int(row.get("num_src"))
    for i in range(n or 0):
        arch = as_int(row.get("src%d_arch" % i))
        val = row.get("src%d_value" % i)
        if arch is not None and isinstance(val, int):
            values[arch] = val
    return values


def check_inject(ev, eligible, ordinal, model, errors, info):
    if model != "M001":
        errors.append("strict IDU chain expects model M001, got %r" % model)
        return None
    if eligible.get("type") != "eligible":
        errors.append("inject parent is not an eligible event")
    if as_int(eligible.get("ordinal")) != ordinal:
        errors.append("eligible ordinal %r != expected %r" % (
            eligible.get("ordinal"), ordinal))
    if ev.get("model") != model or eligible.get("model") != model:
        errors.append("IDU trace model %r/%r != configured %r" % (
            ev.get("model"), eligible.get("model"), model))
    for key in ("pc", "raw_word"):
        if ev.get(key) != eligible.get(key):
            errors.append("inject %s != eligible %s" % (key, key))
    if str(ev.get("normal_leaf", "")).lower() != "add":
        errors.append("normal_leaf %r != add" % ev.get("normal_leaf"))
    if ev.get("normal_leaf") != eligible.get("normal_leaf"):
        errors.append("normal_leaf mismatch with eligible event")
    if ev.get("decoded_leaf") != "AddXSReg":
        errors.append("decoded_leaf %r != AddXSReg" % ev.get("decoded_leaf"))
    if ev.get("actual_leaf") != "sub":
        errors.append("actual_leaf %r != sub" % ev.get("actual_leaf"))
    raw = as_int(ev.get("raw_word"))
    if raw is None:
        errors.append("invalid raw_word")
        return None
    fields = {k: as_int(ev.get(k)) for k in (
        "rd", "rn", "rm", "shift_amt", "shift_type", "sf", "s_bit")}
    rd, rn, rm = raw & 31, (raw >> 5) & 31, (raw >> 16) & 31
    if fields["rd"] != rd or fields["rn"] != rn or fields["rm"] != rm:
        errors.append("register fields %r do not match raw_word" % fields)
    if fields["shift_amt"] != ((raw >> 10) & 0x3f) or \
            fields["shift_type"] != ((raw >> 22) & 3):
        errors.append("shift fields do not match raw_word")
    if fields["sf"] != 1 or fields["s_bit"] != 0:
        errors.append("unexpected ADD form sf/s_bit=%r/%r" % (
            fields["sf"], fields["s_bit"]))
    src_arch = ev.get("src_arch")
    dst_arch = ev.get("dst_arch")
    if as_int(ev.get("num_src")) != 2 or as_int(ev.get("num_dst")) != 1:
        errors.append("faulty SUB must have 2 sources and 1 destination")
    if not isinstance(src_arch, list) or sorted(src_arch) != sorted([rn, rm]):
        errors.append("src_arch %r does not match rn/rm %r/%r" % (
            src_arch, rn, rm))
    if dst_arch != [rd]:
        errors.append("dst_arch %r != [rd=%r]" % (dst_arch, rd))
    info.update(rd=rd, rn=rn, rm=rm, normal_leaf=ev.get("normal_leaf"),
                decoded_leaf=ev.get("decoded_leaf"),
                actual_leaf=ev.get("actual_leaf"))
    return {"rd": rd, "rn": rn, "rm": rm, "sf": fields["sf"],
            "src_arch": src_arch, "inject_id": as_int(ev.get("event_id")),
            "eligible_id": as_int(eligible.get("event_id"))}


def check_control(control_rows, ordinal, masked, errors, info):
    runs = [r for r in control_rows if r.get("type") == "run_start"]
    if len(runs) != 1:
        errors.append("control run_start count %d != 1" % len(runs))
        return None
    run = runs[0]
    info["control_model"] = run.get("model")
    if run.get("mutation_enabled") is not False:
        errors.append("control run has mutation_enabled=%r" % run.get("mutation_enabled"))
    if [r for r in control_rows if r.get("type") == "inject"]:
        errors.append("control trace contains inject events")
    eligs = [r for r in control_rows if r.get("type") == "eligible"
             and as_int(r.get("ordinal")) == ordinal]
    if len(eligs) != 1:
        errors.append("control eligible ordinal %r count %d != 1" % (ordinal, len(eligs)))
        return None
    ce = eligs[0]
    built = [r for r in control_rows if r.get("type") == "eligible_built"
             and as_int(r.get("parent_event_id")) == as_int(ce.get("event_id"))]
    if len(built) != 1:
        errors.append("control eligible_built count %d != 1" % len(built))
        return None
    cb = built[0]
    cseq = as_int(cb.get("seq"))
    if cseq is None or cseq <= 0:
        errors.append("control built seq invalid")
    ret = [r for r in control_rows if r.get("type") == "eligible_retired"
           and as_int(r.get("eligible_ordinal")) == ordinal
           and r.get("retired") is True]
    if masked:
        if ret:
            errors.append("masked control ordinal unexpectedly commits")
        if [r for r in control_rows if r.get("type") == "eligible_qualified"
                and as_int(r.get("seq")) == cseq]:
            errors.append("masked control target unexpectedly qualifies")
        if [r for r in control_rows if r.get("type") == "retire"
                and as_int(r.get("seq")) == cseq]:
            errors.append("masked control target has retire event")
        later = sorted((r for r in control_rows
                        if r.get("type") == "eligible_retired"
                        and r.get("retired") is True
                        and as_int(r.get("eligible_ordinal")) is not None
                        and as_int(r.get("eligible_ordinal")) > ordinal),
                       key=lambda r: as_int(r.get("eligible_ordinal")))
        if not later:
            errors.append("masked control has no later committed instance")
        info.update(control_seq=cseq, control_eligible=ce.get("event_id"),
                    control_built=cb.get("event_id"),
                    control_static=cb.get("static_name"))
        return {"seq": cseq, "eligible": ce, "built": cb,
                "later": later[0] if later else None, "run": run}
    if len(ret) != 1:
        errors.append("control retired ordinal count %d != 1" % len(ret))
        return None
    cr = ret[0]
    if as_int(cr.get("seq")) != cseq:
        errors.append("control retired seq %r != built seq %r" % (
            cr.get("seq"), cseq))
    if str(cb.get("static_name", "")).lower() != "add":
        errors.append("control static_name %r != add" % cb.get("static_name"))
    info.update(control_seq=cseq, control_eligible=ce.get("event_id"),
                control_built=cb.get("event_id"),
                control_retired=cr.get("event_id"),
                control_dst0=cr.get("dst0_value"))
    return {"seq": cseq, "eligible": ce, "built": cb, "retired": cr,
            "run": run}


def check_target_chain(inj_rows, ev, einfo, ctrl_info, ordinal, model, errors, info):
    elig_id = einfo["eligible_id"]
    seq = None
    built = [r for r in inj_rows if r.get("type") == "inst_built"
             and as_int(r.get("parent_event_id")) == einfo["inject_id"]]
    if len(built) != 1:
        errors.append("inst_built count %d != 1" % len(built))
        return None
    ib = built[0]
    seq = as_int(ib.get("seq"))
    if seq is None or seq <= 0:
        errors.append("inst_built seq invalid")
        return None
    if seq != ctrl_info["seq"]:
        errors.append("inject target seq %r != control seq %r" % (
            seq, ctrl_info["seq"]))
    if ib.get("pc") != ev.get("pc") or ib.get("raw_word") != ev.get("raw_word"):
        errors.append("inst_built pc/raw_word mismatch with inject event")
    eb = [r for r in inj_rows if r.get("type") == "eligible_built"
          and as_int(r.get("parent_event_id")) == elig_id
          and as_int(r.get("seq")) == seq]
    if len(eb) != 1:
        errors.append("inject eligible_built count %d != 1" % len(eb))
    elif eb[0].get("static_name") != ev.get("actual_leaf"):
        errors.append("eligible_built static_name %r != actual_leaf %r" % (
            eb[0].get("static_name"), ev.get("actual_leaf")))
    qual = [r for r in inj_rows if r.get("type") == "eligible_qualified"
            and as_int(r.get("seq")) == seq]
    if len(qual) != 1:
        errors.append("eligible_qualified count %d != 1" % len(qual))
    elif as_int(qual[0].get("eligible_ordinal")) != ordinal:
        errors.append("eligible_qualified ordinal mismatch")
    ren = [r for r in inj_rows if r.get("type") == "rename_target"
           and as_int(r.get("parent_event_id")) == einfo["inject_id"]
           and as_int(r.get("seq")) == seq]
    if len(ren) != 1:
        errors.append("rename_target count %d != 1" % len(ren))
        return None
    rt = ren[0]
    if as_int(rt.get("dst0_arch")) != einfo["rd"]:
        errors.append("rename_target dst0_arch %r != rd %r" % (
            rt.get("dst0_arch"), einfo["rd"]))
    phys = as_int(rt.get("dst0_phys"))
    if phys is None or phys < 0:
        errors.append("rename_target dst0_phys invalid")
    src_vals = reg_values(rt)
    info["target_seq"] = seq
    info["rename_event"] = rt.get("event_id")
    info["dst0_phys"] = phys
    return {"seq": seq, "inst_built": ib, "rename": rt, "phys": phys,
            "src_vals": src_vals}


def check_retire(inj_rows, ev, einfo, chain, ctrl_info, ordinal, errors, info):
    seq, phys = chain["seq"], chain["phys"]
    ctrl_vals = reg_values(ctrl_info["retired"])
    rn, rm, rd = einfo["rn"], einfo["rm"], einfo["rd"]
    if rn not in chain["src_vals"] or rm not in chain["src_vals"]:
        errors.append("rename_target missing rn/rm source values")
        return None
    v_rn, v_rm = chain["src_vals"][rn], chain["src_vals"][rm]
    mask = (1 << 64) - 1 if einfo["sf"] else (1 << 32) - 1
    normal = (v_rn + v_rm) & mask
    faulty = (v_rn - v_rm) & mask
    if ctrl_vals.get(rn) != v_rn or ctrl_vals.get(rm) != v_rm:
        errors.append("inject source operands differ from control: %r vs %r" % (
            {rn: v_rn, rm: v_rm}, {rn: ctrl_vals.get(rn), rm: ctrl_vals.get(rm)}))
    cval = ctrl_info["retired"].get("dst0_value")
    if cval != normal:
        errors.append("control committed %r != normal ADD result %r" % (cval, normal))
    if as_int(ctrl_info["retired"].get("dst0_arch")) != rd:
        errors.append("control dst0_arch != rd")
    er = [r for r in inj_rows if r.get("type") == "eligible_retired"
          and as_int(r.get("eligible_ordinal")) == ordinal
          and as_int(r.get("seq")) == seq and r.get("retired") is True]
    if len(er) != 1:
        errors.append("inject eligible_retired count %d != 1" % len(er))
        return None
    er0 = er[0]
    if as_int(er0.get("dst0_arch")) != rd or as_int(er0.get("dst0_phys")) != phys:
        errors.append("eligible_retired destination does not match target")
    if er0.get("dst0_value") != faulty:
        errors.append("committed faulty value %r != expected %r" % (
            er0.get("dst0_value"), faulty))
    iregs = reg_values(er0)
    if iregs.get(rn) != v_rn or iregs.get(rm) != v_rm:
        errors.append("eligible_retired source operands mismatch")
    ret = [r for r in inj_rows if r.get("type") == "retire"
           and as_int(r.get("seq")) == seq and r.get("is_target") is True]
    if len(ret) != 1:
        errors.append("target retire count %d != 1" % len(ret))
        return None
    rr = ret[0]
    if rr.get("retired") is not True:
        errors.append("target retire not marked retired")
    if as_int(rr.get("parent_event_id")) != einfo["inject_id"]:
        errors.append("target retire parent != inject event")
    if rr.get("dst0_value") != faulty:
        errors.append("target retire dst0_value %r != %r" % (
            rr.get("dst0_value"), faulty))
    if as_int(rr.get("dst0_arch")) != rd or as_int(rr.get("dst0_phys")) != phys:
        errors.append("target retire destination does not match target")
    info.update(normal_value=normal, faulty_value=faulty,
                retired_event=rr.get("event_id"),
                eligible_retired_event=er0.get("event_id"))
    return {"faulty": faulty, "normal": normal, "event": rr,
            "eligible_retired": er0}


def check_consumers(inj_rows, ev, einfo, chain, ret, ordinal, errors, info):
    pid = einfo["inject_id"]
    rd, phys, seq = einfo["rd"], chain["phys"], chain["seq"]
    faulty = ret["faulty"]
    cands = [r for r in inj_rows if r.get("type") == "consumer_rename"
             and as_int(r.get("parent_event_id")) == pid
             and as_int(r.get("taint_parent_event")) == pid
             and as_int(r.get("seq")) is not None
             and as_int(r.get("seq")) > seq]
    verified = []
    for cr in cands:
        slot = as_int(cr.get("consumer_src_slot"))
        if slot is None or slot < 0 or slot >= (as_int(cr.get("num_src")) or 0):
            continue
        arch = as_int(cr.get("consumer_src_arch"))
        p = as_int(cr.get("consumer_src_phys"))
        val = cr.get("src%d_value" % slot)
        if arch != rd or p != phys or val != faulty:
            continue
        if as_int(cr.get("src%d_arch" % slot)) != rd or \
                as_int(cr.get("src%d_phys" % slot)) != phys:
            continue
        tick = as_int(cr.get("tick")) or 0
        reused = [r for r in inj_rows if r.get("type") == "overwrite_waw"
                  and as_int(r.get("old_phys")) == phys
                  and as_int(r.get("overwrite_arch")) == rd
                  and (as_int(r.get("tick")) or 0) <= tick]
        if reused:
            continue
        rets = [r for r in inj_rows if r.get("type") == "consumer_retire"
                and as_int(r.get("parent_event_id")) == as_int(cr.get("event_id"))
                and as_int(r.get("seq")) == as_int(cr.get("seq"))
                and r.get("retired") is True]
        good_ret = None
        for cre in rets:
            if as_int(cre.get("src%d_arch" % slot)) != rd or \
                    as_int(cre.get("src%d_phys" % slot)) != phys:
                continue
            if cre.get("src%d_value" % slot) != faulty:
                continue
            if (as_int(cre.get("tick")) or 0) < tick:
                continue
            good_ret = cre
            break
        if good_ret is not None:
            verified.append((cr, good_ret))
    info["direct_consumers"] = len(cands)
    info["verified_consumer_chains"] = len(verified)
    if not verified:
        errors.append("no verified consumer_rename -> consumer_retire chain")
        info["consumer_verified"] = False
    else:
        cr, cre = verified[0]
        info["consumer_verified"] = True
        info["consumer_rename_event"] = cr.get("event_id")
        info["consumer_retire_event"] = cre.get("event_id")
        info["consumer_seq"] = cr.get("seq")
    return bool(verified)


def check_inject_header(inj_rows, ordinal, model, errors, info):
    runs = [r for r in inj_rows if r.get("type") == "run_start"]
    if len(runs) != 1:
        errors.append("inject run_start count %d != 1" % len(runs))
        return None
    run = runs[0]
    if run.get("model") != model:
        errors.append("inject run_start model %r != %r" % (run.get("model"), model))
    if run.get("mutation_enabled") is not True:
        errors.append("inject run_start mutation_enabled != true")
    if as_int(run.get("target_ordinal")) != ordinal:
        errors.append("inject target_ordinal %r != %r" % (
            run.get("target_ordinal"), ordinal))
    return run


def check_masked_outputs(inj_rows, ev, einfo, ctrl_info, chain, ordinal, errors, info):
    seq = chain["seq"]
    for typ in ("eligible_qualified", "eligible_retired", "retire"):
        hits = [r for r in inj_rows if r.get("type") == typ
                and (as_int(r.get("seq")) == seq
                     or (typ == "eligible_retired" and
                         as_int(r.get("eligible_ordinal")) == ordinal))]
        if hits:
            errors.append("masked target has %s event" % typ)
    pid = einfo["inject_id"]
    cons = [r for r in inj_rows
            if r.get("type") in ("consumer_rename", "consumer_retire")
            and (as_int(r.get("parent_event_id")) == pid
                 or as_int(r.get("taint_parent_event")) == pid)]
    if cons:
        errors.append("masked run has consumers of injected event")
    later_ctrl = ctrl_info.get("later")
    if later_ctrl is None:
        errors.append("no control later committed instance to corroborate")
    else:
        cord = as_int(later_ctrl.get("eligible_ordinal"))
        later_inj = [r for r in inj_rows if r.get("type") == "eligible_retired"
                     and as_int(r.get("eligible_ordinal")) == cord
                     and r.get("retired") is True]
        if len(later_inj) != 1:
            errors.append("inject later committed ordinal %r count %d != 1" % (
                cord, len(later_inj)))
        else:
            li = later_inj[0]
            if as_int(li.get("seq")) != as_int(later_ctrl.get("seq")):
                errors.append("later committed seq differs from control")
            if li.get("dst0_value") != later_ctrl.get("dst0_value"):
                errors.append("later committed value differs from control")
    info["masked"] = not errors
    return not errors


def validate_idu(control_path, inject_path, ordinal, masked=False):
    control_path, inject_path = Path(control_path), Path(inject_path)
    info = {"ordinal": ordinal, "masked_requested": bool(masked)}
    errors = []
    statuses = []
    csel, _, cst, cerr = load_run_config(control_path.parent)
    isel, _, ist, ierr = load_run_config(inject_path.parent)
    errors.extend(cerr + ierr)
    statuses.extend([cst, ist])
    if csel is None or isel is None:
        return _result(_status_of(statuses), errors, **info)
    if csel.get("unit") != "IDU" or csel.get("inject") is not False:
        errors.append("control selection is not IDU count-only")
    if isel.get("unit") != "IDU" or isel.get("inject") is not True:
        errors.append("inject selection is not IDU inject")
    if csel.get("model") != isel.get("model"):
        errors.append("control/inject selection model mismatch")
    model = isel.get("model")
    info["model"] = model
    if model != "M001":
        errors.append("strict IDU validation expects M001, got %r" % model)
    obj = next(iter(isel.get("objects", {}).values()), {})
    if as_int(obj.get("targetOrdinal")) != ordinal:
        errors.append("inject targetOrdinal %r != %r" % (
            obj.get("targetOrdinal"), ordinal))
    ctrl, cst, cerr = read_jsonl_strict(control_path, "IDU control events")
    inj, ist, ierr = read_jsonl_strict(inject_path, "IDU inject events")
    statuses.extend([cst, ist])
    errors.extend(cerr + ierr)
    if ctrl is None or inj is None:
        return _result(_status_of(statuses), errors, **info)
    integrity = trace_integrity(ctrl, label="IDU control") + \
        trace_integrity(inj, label="IDU inject")
    if integrity:
        return _result(FAIL, errors + integrity, **info)
    ctrl_info = check_control(ctrl, ordinal, masked, errors, info)
    ctrl_errors_before = len(errors)
    run = check_inject_header(inj, ordinal, model, errors, info)
    injects = [r for r in inj if r.get("type") == "inject"]
    if len(injects) != 1:
        errors.append("inject events=%d != 1" % len(injects))
        return _result(FAIL, errors, **info)
    ev = injects[0]
    info["inject_event"] = ev.get("event_id")
    parent = next((r for r in inj
                   if as_int(r.get("event_id")) == as_int(ev.get("parent_event_id"))
                   and r.get("type") == "eligible"), {})
    if not parent:
        errors.append("inject parent eligible event missing")
        return _result(FAIL, errors, **info)
    einfo = check_inject(ev, parent, ordinal, model, errors, info)
    if einfo is None or ctrl_info is None:
        return _result(FAIL, errors, **info)
    if run is not None and run.get("target_pc") != ev.get("pc"):
        errors.append("run_start target_pc != inject pc")
    if ctrl_info["built"].get("pc") != ev.get("pc"):
        errors.append("control target pc mismatch")
    if masked:
        chain = check_masked_chain(inj, ev, einfo, ctrl_info, ordinal,
                                   errors, info)
        if chain is not None:
            check_masked_outputs(inj, ev, einfo, ctrl_info, chain, ordinal,
                                 errors, info)
    else:
        chain = check_target_chain(inj, ev, einfo, ctrl_info, ordinal, model,
                                   errors, info)
        if chain is not None:
            ret = check_retire(inj, ev, einfo, chain, ctrl_info, ordinal,
                               errors, info)
            if ret is not None:
                check_consumers(inj, ev, einfo, chain, ret, ordinal,
                                errors, info)
    if errors:
        return _result(FAIL, errors, **info)
    return _result(PASS, [], **info)



def check_masked_chain(inj_rows, ev, einfo, ctrl_info, ordinal, errors, info):
    built = [r for r in inj_rows if r.get("type") == "inst_built"
             and as_int(r.get("parent_event_id")) == einfo["inject_id"]]
    if len(built) != 1:
        errors.append("masked inst_built count %d != 1" % len(built))
        return None
    ib = built[0]
    seq = as_int(ib.get("seq"))
    if seq is None or seq <= 0 or seq != ctrl_info["seq"]:
        errors.append("masked target seq %r != control seq %r" % (
            seq, ctrl_info["seq"]))
    if ib.get("pc") != ev.get("pc") or ib.get("raw_word") != ev.get("raw_word"):
        errors.append("masked inst_built pc/raw_word mismatch")
    eb = [r for r in inj_rows if r.get("type") == "eligible_built"
          and as_int(r.get("parent_event_id")) == einfo["eligible_id"]
          and as_int(r.get("seq")) == seq]
    if len(eb) != 1:
        errors.append("masked eligible_built count %d != 1" % len(eb))
    elif eb[0].get("static_name") != ev.get("actual_leaf"):
        errors.append("masked eligible_built is not faulty decode")
    info["target_seq"] = seq
    return {"seq": seq, "inst_built": ib}
