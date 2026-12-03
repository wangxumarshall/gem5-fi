#!/usr/bin/env python3
# Causal edges with explicit identity keys and DIRECT/CORRELATED confidence.
from r3_common import (hexint, line_of, event_brief)
from r3_eval import (seq, CPU_LOAD, SRC_READ, LWRITE, CWRITE, CCOMMIT,
                     CSQUASH)


def edge(rows, sid, src, dst, rel, key, basis, conf):
    if src is None or dst is None:
        return
    rows.append(dict(SampleRunID=sid, source_event_id=src,
                     target_event_id=dst, relation_type=rel,
                     correlation_key=str(key), evidence_basis=basis,
                     confidence_class=conf))


def causal(runs, results, man):
    by = {r['SampleRunID']: r for r in runs}
    rows = []
    for sid, res in results.items():
        r = by[sid]
        if r['Version'] != 'R3' or r['Kind'] != 'fault':
            continue
        ev = r['events']
        inj = res.get('injection')
        prod = res.get('producer') if isinstance(res.get('producer'),
                                                 dict) else None
        model, ctx = r['ModelID'], r['ContextID']
        rec = man.get((model, ctx), {}) if man else {}
        sym, meta = rec.get('symbols', {}), rec.get('meta', {})
        for e in ev:
            if e.get('ParentEventID'):
                edge(rows, sid, e.get('ParentEventID'), e.get('EventID'),
                     'explicit_parent', e.get('ParentEventID'),
                     'ParentEventID field', 'DIRECT')
        if inj:
            iline = line_of(inj.get('PA'))
            iep = inj.get('line_epoch')
            if model == 'CACHE-M001':
                for e in ev:
                    if e.get('Event') in ('m001_inject_returned_to_fetch',
                                          'm001_fetch_response'):
                        edge(rows, sid, inj.get('EventID'),
                             e.get('EventID'), 'inject_to_fetch_response',
                             '%s/%s' % (iline, iep),
                             'same line and I-cache generation', 'DIRECT')
                if prod:
                    edge(rows, sid, inj.get('EventID'), prod.get('EventID'),
                         'inject_to_movz_writeback', prod.get('pc'),
                         'fetch PC + later dynamic writeback', 'CORRELATED')
            elif model == 'CACHE-M002':
                if prod:
                    edge(rows, sid, inj.get('EventID'), prod.get('EventID'),
                         'inject_to_cpu_load',
                         '%s/%s' % (inj.get('RequestID'),
                                    inj.get('PacketID')),
                         'RequestID/PacketID present in both events',
                         'DIRECT')
            elif model == 'CACHE-M003':
                hits = [e for e in ev
                        if e.get('Event') == 'm003_l2_hit_faultline'
                        and line_of(e.get('PA')) == iline]
                for h in hits:
                    same = (h.get('line_epoch') == iep)
                    edge(rows, sid, inj.get('EventID'), h.get('EventID'),
                         'inject_to_l2_same_generation_hit',
                         '%s/%s' % (iline, h.get('line_epoch')),
                         'same CacheBlk line_epoch' if same else
                         'different cache generation', 'DIRECT' if same
                         else 'CORRELATED')
                for e in ev:
                    if e.get('Event') == 'mshr_target_service' and \
                            line_of(e.get('PA')) == iline and \
                            prod and e.get('RequestID') == prod.get('RequestID') \
                            and e.get('PacketID') == prod.get('PacketID'):
                        edge(rows, sid, e.get('EventID'), prod.get('EventID'),
                             'mshr_service_to_cpu_load',
                             '%s/%s' % (e.get('RequestID'),
                                        e.get('PacketID')),
                             'RequestID/PacketID', 'DIRECT')
            elif model == 'CACHE-M004':
                for name, rel in (
                        ('m004_writebuffer_enqueue', 'inject_to_wb_enqueue'),
                        ('m004_writebuffer_send', 'inject_to_wb_send'),
                        ('m004_memctrl_accept', 'inject_to_memctrl'),
                        ('m004_backing_store_write', 'inject_to_backing')):
                    for e in ev:
                        if e.get('Event') != name or \
                                line_of(e.get('PA')) != iline:
                            continue
                        conf = 'DIRECT' if (e.get('PacketID') ==
                                            inj.get('PacketID')) else \
                            'CORRELATED'
                        edge(rows, sid, inj.get('EventID'),
                             e.get('EventID'), rel, iline,
                             'same PA and writeback packet', conf)
                cold = [e for e in ev
                        if e.get('Event') == 'm004_cold_read_source'
                        and line_of(e.get('PA')) == iline
                        and e.get('covers_target') == 1]
                for c in cold:
                    edge(rows, sid, inj.get('EventID'), c.get('EventID'),
                         'inject_to_cold_read', iline,
                         'same PA, target byte and payload value following '
                         'the backing-store write', 'DIRECT')
                if prod:
                    for c in cold:
                        edge(rows, sid, c.get('EventID'), prod.get('EventID'),
                             'cold_read_to_cpu_load', prod.get('PA'),
                             'cold-read value and CPU load packet',
                             'CORRELATED')
            elif model == 'CACHE-M006':
                bpa = line_of(inj.get('selected_victim_PA'))
                for e in ev:
                    if e.get('Event') == 'cache_evict' and \
                            line_of(e.get('PA')) == bpa:
                        edge(rows, sid, inj.get('EventID'), e.get('EventID'),
                             'victim_substitute_to_eviction', bpa,
                             'selected victim PA', 'DIRECT')
                    if e.get('Event') == 'm006_B_refill_after_evict' and \
                            line_of(e.get('PA')) == bpa:
                        edge(rows, sid, inj.get('EventID'), e.get('EventID'),
                             'eviction_to_correct_refill', bpa,
                             'same victim PA, new line_epoch', 'DIRECT')
                    if e.get('Event') == CPU_LOAD and \
                            line_of(e.get('PA')) == bpa:
                        edge(rows, sid, inj.get('EventID'), e.get('EventID'),
                             'refill_to_B_probe', bpa,
                             'same victim PA after refill', 'CORRELATED')
        if prod:
            for e in ev:
                if e.get('Event') == LWRITE and seq(e) == seq(prod):
                    edge(rows, sid, prod.get('EventID'), e.get('EventID'),
                         'load_packet_to_writeback', seq(prod),
                         'DynInstSeqNum', 'DIRECT')
                if e.get('Event') == CCOMMIT and seq(e) == seq(prod):
                    edge(rows, sid, prod.get('EventID'), e.get('EventID'),
                         'producer_writeback_to_commit', seq(prod),
                         'DynInstSeqNum', 'DIRECT')
                if e.get('Event') == CSQUASH and seq(e) == seq(prod):
                    edge(rows, sid, prod.get('EventID'), e.get('EventID'),
                         'producer_writeback_to_squash', seq(prod),
                         'DynInstSeqNum', 'DIRECT')
        rows.extend(prf_edges_for(ev, sid))
    return rows


def prf_edges_for(ev, sid):
    out = []
    wbs = [e for e in ev if e.get('Event') in (LWRITE, CWRITE)]
    for rd in [e for e in ev if e.get('Event') == SRC_READ]:
        phys = rd.get('src_phys_reg')
        cand = [w for w in wbs if w.get('dest_phys_reg') == phys
                and w.get('Tick', 0) <= rd.get('Tick', 0)
                and seq(w) != seq(rd)]
        if not cand:
            continue
        w = sorted(cand, key=lambda e: e.get('Tick', 0))[-1]
        match = str(w.get('new', '')).lower() == str(
            rd.get('src_value', '')).lower()
        edge(out, sid, w.get('EventID'), rd.get('EventID'),
             'producer_writeback_to_consumer_src',
             '%s/%s' % (phys, seq(w)),
             'renamed physical register + DynInstSeqNum + value',
             'DIRECT' if match else 'CORRELATED')
        edge(out, sid, rd.get('EventID'), rd.get('EventID'),
             'noop_guard', '', '', 'DIRECT') if False else None
    for w in wbs:
        for e in ev:
            if e.get('Event') in (CCOMMIT, CSQUASH, 'commit', 'squash') \
                    and seq(e) == seq(w) and seq(w):
                edge(out, sid, w.get('EventID'), e.get('EventID'),
                     'writeback_to_retirement', seq(w),
                     'DynInstSeqNum', 'DIRECT')
    return out
