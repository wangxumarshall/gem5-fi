#!/usr/bin/env python3
# Per-model stage evaluation for R3.
# Every edge is derived from a dynamic identity. No stage becomes TRUE just
# because an event of the same class exists somewhere later in the trace.
import os

from r3_common import (TRUE, FALSE, UNKNOWN, NA, bit_of, byte_at, eid,
                       hexint, line_of, stage, event_brief, after, by_event,
                       find_injection, actual_ordinal, pick_control)

CPU_LOAD = 'cpu_load_packet_received'
SRC_READ = 'cpu_src_read'
LWRITE = 'load_result_writeback'
CWRITE = 'consumer_writeback'
CCOMMIT = 'cpu_commit'
CSQUASH = 'cpu_squash_inst'


def seq(e):
    return e.get('DynInstSeqNum', 0) if e else 0


def pcs(events, names):
    return [e for e in events if e.get('pc') in names]


def by_seq(events, name, s):
    return [e for e in events if e.get('Event') == name and seq(e) == s]


def consumer_reads(events, phys, producer_seq, tick):
    if not phys or phys < 0:
        return []
    return [e for e in events if e.get('Event') == SRC_READ
            and e.get('src_phys_reg') == phys
            and seq(e) != producer_seq and e.get('Tick', 0) >= tick]


def retirement(events, s):
    wb = [e for e in events if e.get('Event') in (LWRITE, CWRITE)
          and seq(e) == s]
    cm = [e for e in events if e.get('Event') in (CCOMMIT, 'commit')
          and seq(e) == s]
    sq = [e for e in events if e.get('Event') == CSQUASH and seq(e) == s]
    sq += [e for e in events if e.get('Event') == 'squash'
           and e.get('squashed_seq', 0) == s and s]
    return wb, cm, sq


def producer_m001(ev, inj, sym, meta):
    # Faulty MOVZ writeback: convenient identity is the fetch PC carried by
    # the injection event plus the target_pcN symbol for the same address.
    fetch = hexint(inj.get('FetchPC'))
    if not fetch:
        ks = (meta or {}).get('k') or []
        for i in range(8):
            pc = sym.get('target_pc%d' % i)
            if pc is None:
                continue
            exp = ks[i] if i < len(ks) else None
            w = [e for e in ev if e.get('Event') == CWRITE
                 and hexint(e.get('pc')) == pc
                 and e.get('Tick', 0) >= inj.get('Tick', 0)
                 and exp is not None and hexint(e.get('new')) !=
                 (exp & ((1 << 64) - 1))]
            if w:
                fetch = pc
                break
    c = [e for e in ev if e.get('Event') == CWRITE
         and hexint(e.get('pc')) == fetch
         and e.get('Tick', 0) >= inj.get('Tick', 0)]
    if not c and fetch:
        c = [e for e in ev if e.get('Event') in (CWRITE, LWRITE)
             and hexint(e.get('pc')) == fetch]
    c = sorted(c, key=lambda e: e.get('Tick', 0))
    return (c[0] if c else None,
            'consumer_writeback at injected FetchPC' if c else
            'no dynamic MOVZ writeback at injected FetchPC')


def producer_load(sample, ev, inj, sym, meta):
    model = sample['ModelID']
    model = sample['ModelID']
    ctx = sample['ContextID']
    line = line_of(inj.get('PA'))
    if model == 'CACHE-M002':
        rid, pid = inj.get('RequestID'), inj.get('PacketID')
        if not rid and not pid:
            # The injection event omits the request identity; the eligible
            # lookup that it names carries it.
            pe = next((e for e in ev
                       if e.get('EventID') == inj.get('ParentEventID')), {})
            rid, pid = pe.get('RequestID'), pe.get('PacketID')
        c = [e for e in ev if e.get('Event') == CPU_LOAD
             and e.get('Tick', 0) >= inj.get('Tick', 0)
             and ((rid and e.get('RequestID') == rid) or
                  (pid and e.get('PacketID') == pid))]
        if not c and 'target_ldr' in sym:
            c = [e for e in ev if e.get('Event') == CPU_LOAD
                 and hexint(e.get('pc')) == sym['target_ldr']]
        c = sorted(c, key=lambda e: e.get('Tick', 0))
        return (c[0] if c else None,
                'CPU load packet matched by RequestID/PacketID or target_ldr',
                None)
    if model == 'CACHE-M003':
        off = int(meta.get('byte_off', 0))
        c = []
        for e in ev:
            if e.get('Event') != CPU_LOAD or line_of(e.get('PA')) != line:
                continue
            if e.get('Tick', 0) < inj.get('Tick', 0):
                continue
            rel = e.get('target_byte_in_pkt')
            if rel is None:
                rel = off - int(e.get('pkt_offset', 0))
            if 0 <= rel < int(e.get('size', 0)):
                c.append(e)
        c = sorted(c, key=lambda e: e.get('Tick', 0))
        # Prefer the demand load whose request produced a same-generation L2
        # hit on the fault line, not the original fill-carrying touch load.
        same = [e for e in ev if e.get('Event') == 'm003_l2_hit_faultline'
                and line_of(e.get('PA')) == line
                and e.get('same_generation') == 1]
        hit_ids = {(e.get('RequestID'), e.get('PacketID')) for e in same}
        preferred = [e for e in c if (e.get('RequestID'),
                                      e.get('PacketID')) in hit_ids]
        if preferred:
            e = preferred[0]
            return (e, 'CPU demand load matched to the same-generation L2 '
                    'hit RequestID/PacketID', None)
        evict = [e for e in ev if e.get('Event') == 'cache_evict'
                 and e.get('Cache') == 'system.cpu.dcache'
                 and line_of(e.get('PA')) == line]
        if evict:
            after_ev = [e for e in c
                        if e.get('Tick', 0) >= min(x.get('Tick', 0)
                                                   for x in evict)]
            if after_ev:
                return (after_ev[0], 'CPU load on fault line after its L1D '
                        'eviction; exact L2-hit packet identity not present',
                        None)
        return (c[0] if c else None,
                'CPU load packet on fault line covering target byte', None)
    if model == 'CACHE-M004':
        off = int(meta.get('byte_off', 0))
        c = []
        for e in ev:
            if e.get('Event') != CPU_LOAD or line_of(e.get('PA')) != line:
                continue
            if e.get('Tick', 0) < inj.get('Tick', 0):
                continue
            rel = off - int(e.get('pkt_offset', 0))
            if 0 <= rel < int(e.get('size', 0)):
                c.append(e)
        c = sorted(c, key=lambda e: e.get('Tick', 0))
        return (c[0] if c else None,
                'cold CPU load packet on fault line covering target byte',
                None)
    return None, 'model has no data-load producer', None


def consumer_block(ev, producer, producer_value=None, prefer=None):
    """Return consumer stage dicts using producer dest phys + DynInstSeqNum."""
    if not producer:
        return {k: stage(UNKNOWN, 'producer load/writeback not identified')
                for k in ('consumer_operand_received', 'consumer_executed',
                          'consumer_writeback', 'consumer_committed',
                          'consumer_squashed')}
    phys = producer.get('dest_phys_reg',
                        producer.get('phys_reg', -1))
    pseq = seq(producer)
    tick = producer.get('Tick', 0)
    reads = consumer_reads(ev, phys, pseq, tick)
    if prefer:
        pset = {hexint(p) for p in prefer if p is not None}
        pref = [x for x in reads if hexint(x.get('pc')) in pset]
        if pref:
            reads = pref + [x for x in reads if x not in pref]
    has_src = bool([e for e in ev if e.get('Event') == SRC_READ])
    if reads:
        cons = reads[0]
        cseq = seq(cons)
        wb, cm, sq = retirement(ev, cseq)
        op = stage(TRUE, 'consumer cpu_src_read reads producer physical '
                   'register', reads, dyninst=cseq, phys_reg=phys,
                   src_value=cons.get('src_value'),
                   producer_value=producer_value)
        ex = stage(TRUE if (wb or cm) else UNKNOWN,
                   'consumer instruction executed and produced a witness',
                   wb + cm, dyninst=cseq)
        wr = stage(TRUE if wb else FALSE,
                   'consumer writeback event exists for same DynInstSeqNum',
                   wb, dyninst=cseq)
        cmt = stage(TRUE if cm else FALSE,
                    'consumer commit event exists for same DynInstSeqNum',
                    cm, dyninst=cseq)
        sqs = stage(TRUE if sq else FALSE,
                    'squash witness exists for same DynInstSeqNum', sq,
                    dyninst=cseq)
        return dict(consumer_operand_received=op,
                    consumer_executed=ex,
                    consumer_writeback=wr,
                    consumer_committed=cmt,
                    consumer_squashed=sqs,
                    _consumer_seq=cseq, _producer_phys=phys)
    state = FALSE if has_src else UNKNOWN
    rule = ('no cpu_src_read for producer physical register' if has_src
            else 'trace has no per-instruction src-read events')
    op = stage(state, rule, [], phys_reg=phys)
    unk = stage(UNKNOWN, rule)
    return dict(consumer_operand_received=op,
                consumer_executed=unk,
                consumer_writeback=unk,
                consumer_committed=unk,
                consumer_squashed=unk,
                _producer_phys=phys)


def eval_m001(sample, ev, ctrl_ev, inj, man):
    rec = man.get((sample['ModelID'], sample['ContextID']), {})
    sym, meta = rec.get('symbols', {}), rec.get('meta', {})
    ctx = sample['ContextID']
    st = {}
    st['fault_applied'] = stage(TRUE if inj and inj.get('applied') == 1
                                else FALSE, 'm001_inject applied',
                                [inj] if inj else [])
    st['cache_state_mutated'] = stage(
        TRUE if inj and inj.get('byte_before') != inj.get('byte_after')
        else FALSE, 'I-cache word XOR recorded in injection event',
        [inj] if inj else [])
    returned = sorted([e for e in after(ev, inj)
                       if e.get('Event') in ('m001_inject_returned_to_fetch',
                                             'm001_fetch_response')],
                      key=lambda e: e.get('Tick', 0))
    st['faulted_data_returned'] = stage(
        TRUE if returned else UNKNOWN,
        'inject/fetch response carries the mutated instruction word',
        returned[:1])
    st['cpu_load_packet_received'] = stage(
        NA, 'M001 is an instruction-fetch fault; no data-load packet')
    prod, rule = producer_m001(ev, inj, sym, meta)
    expected = None
    idx = None
    for i in range(8):
        if sym.get('target_pc%d' % i) == hexint(inj.get('FetchPC')):
            idx = i
    ks = (meta or {}).get('k') or []
    if idx is not None and idx < len(ks):
        expected = ks[idx]
    if prod:
        st['consumer_operand_received'] = None
        pref1 = {sym.get('consume_pc%d' % i) for i in range(8)} | \
                {sym.get('consume2_pc%d' % i) for i in range(8)} | \
                {sym.get('temp_pc%d' % i) for i in range(8)} | \
                {sym.get('eor_pc%d' % i) for i in range(8)}
        cb = consumer_block(ev, prod,
                            prod.get('new') if prod else None, prefer=pref1)
        # M001 producer is a MOVZ, not a load; map its writeback as producer.
        st.update({k: cb[k] for k in (
            'consumer_operand_received', 'consumer_executed',
            'consumer_writeback', 'consumer_committed',
            'consumer_squashed') if k in cb})
        pseq = seq(prod)
        pval = hexint(prod.get('new'))
        faulted = (expected is not None and
                   pval != (expected & ((1 << 64) - 1)))
        st['_faulted_instruction'] = event_brief(prod)
        st['_expected_value'] = hexint(expected) if expected is not None else None
        st['_faulted_value'] = pval
    else:
        for k in ('consumer_operand_received', 'consumer_executed',
                  'consumer_writeback', 'consumer_committed',
                  'consumer_squashed'):
            st[k] = stage(UNKNOWN, rule)
        faulted = None
    overwrite = []
    recovered = FALSE
    if ctx == 'C03':
        opcs = {hexint(sym.get('overwrite_pc%d' % i)) for i in range(8)}
        wb_over = [e for e in after(ev, inj) if e.get('Event') == CWRITE
                   and hexint(e.get('pc')) in opcs]
        wb_over = sorted(wb_over, key=lambda e: e.get('Tick', 0))
        if wb_over:
            ophys = wb_over[0].get('dest_phys_reg', -1)
            reads = consumer_reads(ev, ophys, seq(wb_over[0]),
                                   wb_over[0].get('Tick', 0))
            _, ocm, _ = retirement(ev, seq(wb_over[0]))
            wrong_reads = consumer_reads(
                ev, prod.get('dest_phys_reg', -1) if prod else -1,
                seq(prod), prod.get('Tick', 0)) if prod else []
            if reads and ocm and not wrong_reads:
                recovered = TRUE
                overwrite = wb_over[:1] + reads[:1] + ocm[:1]
        st['value_overwritten'] = stage(
            recovered, 'overwrite MOVZ writeback is the version read by the '
            'consumer; faulty version has no architectural reader',
            overwrite)
        st['value_recovered'] = stage(
            recovered, 'correct overwrite value reaches the consumer',
            overwrite)
    else:
        st['value_overwritten'] = stage(NA, 'no overwrite design in context')
        st['value_recovered'] = stage(NA, 'no overwrite design in context')
    return st, prod, faulted, (expected if expected is not None else None)


def eval_m002(sample, ev, ctrl_ev, inj, man):
    rec = man.get((sample['ModelID'], sample['ContextID']), {})
    sym, meta = rec.get('symbols', {}), rec.get('meta', {})
    ctx = sample['ContextID']
    st = {}
    st['fault_applied'] = stage(TRUE if inj and inj.get('applied') == 1
                                else FALSE, 'm002_inject applied',
                                [inj] if inj else [])
    st['cache_state_mutated'] = stage(
        TRUE if inj else FALSE,
        'A lookup is served from legal same-set way B', [inj] if inj else [])
    ret = [e for e in after(ev, inj) if e.get('Event') == 'm002_data_returned']
    st['faulted_data_returned'] = stage(
        TRUE if (inj and 'returned_B_byte' in inj) or ret else UNKNOWN,
        'injection/data-return event names returned B byte',
        ([inj] if inj else []) + ret[:1])
    prod, rule, _ = producer_load(sample, ev, inj, sym, meta)
    if prod:
        b0 = byte_at(prod, 0)
        faulted = (b0 == 0xbb or hexint(prod.get('data64')) ==
                   0xbbbbbbbbbbbbbbbb)
        st['cpu_load_packet_received'] = stage(
            TRUE, rule, [prod], dyninst=seq(prod),
            request_id=prod.get('RequestID'), packet_id=prod.get('PacketID'),
            target_byte_value=('0x%02x' % b0) if b0 is not None else None)
        st.update({k: v for k, v in consumer_block(
            ev, prod, prod.get('data64'),
            prefer={sym.get('consumer_pc')}).items()
            if not k.startswith('_')})
    else:
        faulted = None
        st['cpu_load_packet_received'] = stage(UNKNOWN, rule)
        st.update({k: v for k, v in consumer_block(ev, None).items()
                   if not k.startswith('_')})
    recovered = FALSE
    over = []
    if ctx == 'C03':
        reload_pc = sym.get('reload_pc')
        rl = sorted([e for e in after(ev, inj) if e.get('Event') == CPU_LOAD
                     and hexint(e.get('pc')) == reload_pc],
                    key=lambda e: e.get('Tick', 0))
        cons_pc = sym.get('consumer_pc')
        final_reads = [e for e in after(ev, inj) if e.get('Event') == SRC_READ
                       and hexint(e.get('pc')) == cons_pc]
        temp_reads = [e for e in after(ev, inj) if e.get('Event') == SRC_READ
                      and hexint(e.get('pc')) in (sym.get('temp_pc'),
                                                  sym.get('temp2_pc'))]
        if rl and final_reads:
            rphys = rl[0].get('dest_phys_reg', -1)
            fr = [e for e in final_reads
                  if e.get('src_phys_reg') == rphys]
            wrong = [e for e in final_reads if prod and
                     e.get('src_phys_reg') == prod.get('dest_phys_reg')]
            if fr and not wrong:
                recovered = TRUE
                over = rl[:1] + fr[:1]
        st['value_overwritten'] = stage(
            recovered, 'correct A reload version is read by the final '
            'consumer; wrong-way version only feeds the temporary chain',
            over + temp_reads[:1])
        st['value_recovered'] = stage(
            recovered, 'correct A reload restores the consumed value', over)
    else:
        st['value_overwritten'] = stage(NA, 'no overwrite design in context')
        st['value_recovered'] = stage(NA, 'no overwrite design in context')
    return st, prod, faulted, None


def eval_m003(sample, ev, ctrl_ev, inj, man):
    rec = man.get((sample['ModelID'], sample['ContextID']), {})
    sym, meta = rec.get('symbols', {}), rec.get('meta', {})
    ctx = sample['ContextID']
    line = line_of(inj.get('PA')) if inj else None
    off = int((meta or {}).get('byte_off', 0))
    st = {}
    st['fault_applied'] = stage(TRUE if inj and inj.get('applied') == 1
                                else FALSE, 'm003_inject applied',
                                [inj] if inj else [])
    st['cache_state_mutated'] = stage(
        TRUE if inj and inj.get('installed_after_xor') is not None else FALSE,
        'L2 CacheBlk installed byte differs from ingress byte',
        [inj] if inj else [])
    aft = after(ev, inj)
    l1fills = [e for e in aft if e.get('Event') == 'line_fill'
               and e.get('Cache') == 'system.cpu.dcache'
               and line_of(e.get('PA')) == line]
    tbit = int((meta or {}).get('bit', 0))
    bad_bit = bit_of(inj.get('installed_after_xor'), tbit) if inj else None
    corrupt_fill = [e for e in l1fills
                    if e.get('ingress_byte') is not None and
                    bit_of(e.get('ingress_byte'), tbit) == bad_bit]
    mshr_corrupt = [e for e in aft
                    if e.get('Event') in ('m003_mshr_blk_corrupt',
                                          'm003_l2_hit_corrupt_block')]
    st['faulted_data_returned'] = stage(
        TRUE if (corrupt_fill or mshr_corrupt) else UNKNOWN,
        'corrupt L2 byte is carried into an L1 fill or MSHR hit response',
        corrupt_fill[:1] + mshr_corrupt[:1])
    hits = [e for e in aft if e.get('Event') == 'm003_l2_hit_faultline'
            and line_of(e.get('PA')) == line]
    same_gen = [e for e in hits if e.get('same_generation') == 1]
    prod, rule, _ = producer_load(sample, ev, inj, sym, meta)
    if prod:
        rel = prod.get('target_byte_in_pkt')
        tval = prod.get('target_byte_value')
        if tval is None and rel is not None:
            b = byte_at(prod, int(rel))
            tval = '0x%02x' % b if b is not None else None
        faulted = (tval is not None and bit_of(tval, tbit) == bad_bit)
        st['cpu_load_packet_received'] = stage(
            TRUE, 'CPU load packet on fault line covers the target byte '
            'and carries the injected bit', [prod], dyninst=seq(prod),
            request_id=prod.get('RequestID'),
            packet_id=prod.get('PacketID'), pa=prod.get('PA'),
            target_byte_value=tval)
        pref3 = {sym.get('cons_pc%d' % i) for i in range(4)} | \
                {sym.get('acc_pc%d' % i) for i in range(4)} | \
                {sym.get('c03_cons_pc%d' % i) for i in range(4)}
        st.update({k: v for k, v in consumer_block(
            ev, prod, tval, prefer=pref3).items()
            if not k.startswith('_')})
    else:
        faulted = None
        st['cpu_load_packet_received'] = stage(UNKNOWN, rule)
        st.update({k: v for k, v in consumer_block(ev, None).items()
                   if not k.startswith('_')})
    evict = [e for e in aft if e.get('Event') == 'cache_evict'
             and e.get('Cache') == 'system.cpu.dcache'
             and line_of(e.get('PA')) == line]
    target_loads = [e for e in aft if e.get('Event') == CPU_LOAD
                    and line_of(e.get('PA')) == line and
                    e.get('target_byte_in_pkt') is not None]
    if ctx == 'C03':
        # Either the corrupt block disappears before any target read
        # (eviction + correct refill), or a new-generation load reads a
        # correct byte.
        refills = [e for e in aft if e.get('Event') == 'line_fill'
                   and line_of(e.get('PA')) == line
                   and e.get('line_epoch') != inj.get('line_epoch')]
        recovered = FALSE
        over = []
        if target_loads and not faulted:
            recovered = TRUE
            over = target_loads[:1]
        elif evict and not target_loads:
            recovered = TRUE
            over = evict[:1] + refills[:1]
        st['value_overwritten'] = stage(
            recovered, 'corrupt L2 block is evicted and a later correct '
            'fill/read replaces it before architectural consumption', over)
        st['value_recovered'] = stage(
            recovered, 'correct new-generation value is the one observed',
            over)
    else:
        st['value_overwritten'] = stage(
            NA, 'same-generation L2 hit path; overwrite not the design')
        st['value_recovered'] = stage(
            NA, 'same-generation L2 hit path; overwrite not the design')
    st['_same_gen_l2_hit'] = same_gen[:1]
    st['_l1_evict'] = evict[:1]
    st['_faulted'] = faulted
    return st, prod, faulted, None


def eval_m004(sample, ev, ctrl_ev, inj, man):
    rec = man.get((sample['ModelID'], sample['ContextID']), {})
    sym, meta = rec.get('symbols', {}), rec.get('meta', {})
    ctx = sample['ContextID']
    line = line_of(inj.get('PA')) if inj else None
    off = int((meta or {}).get('byte_off', 0))
    st = {}
    st['fault_applied'] = stage(TRUE if inj and inj.get('applied') == 1
                                else FALSE, 'm004_inject applied',
                                [inj] if inj else [])
    st['cache_state_mutated'] = stage(
        TRUE if inj and inj.get('payload_before') != inj.get('payload_after')
        else FALSE, 'WritebackDirty in-flight payload byte XOR',
        [inj] if inj else [])
    aft = after(ev, inj)
    enq = [e for e in aft if e.get('Event') == 'm004_writebuffer_enqueue'
           and line_of(e.get('PA')) == line]
    snd = [e for e in aft if e.get('Event') == 'm004_writebuffer_send'
           and line_of(e.get('PA')) == line]
    mctrl = [e for e in aft if e.get('Event') == 'm004_memctrl_accept'
             and line_of(e.get('PA')) == line]
    memw = [e for e in aft if e.get('Event') == 'm004_backing_store_write'
            and line_of(e.get('PA')) == line]
    memw_corrupt = [e for e in memw
                    if hexint(e.get('backing_store_byte')) ==
                    hexint(inj.get('payload_after'))] if inj else []
    cold = [e for e in aft if e.get('Event') == 'm004_cold_read_source'
            and line_of(e.get('PA')) == line and
            e.get('covers_target') == 1 and
            hexint(e.get('target_byte_value')) ==
            hexint(inj.get('payload_after'))] if inj else []
    cold_corrupt = [e for e in aft
                    if e.get('Event') == 'm004_cold_read_corrupt'
                    and line_of(e.get('PA')) == line]
    st['faulted_data_returned'] = stage(
        TRUE if (cold or cold_corrupt) else UNKNOWN,
        'corrupt backing-store byte is carried into the L2 fill / cold read '
        'and then into the CPU load packet',
        cold[:1] + cold_corrupt[:1] + memw_corrupt[:1])
    prod, rule, _ = producer_load(sample, ev, inj, sym, meta)
    if prod:
        rel = off - int(prod.get('pkt_offset', 0))
        b = byte_at(prod, rel)
        faulted = (inj and b is not None and
                   b == hexint(inj.get('payload_after')))
        st['cpu_load_packet_received'] = stage(
            TRUE, 'CPU cold load packet on the fault line covers the '
            'target byte', [prod], dyninst=seq(prod),
            request_id=prod.get('RequestID'),
            packet_id=prod.get('PacketID'), pa=prod.get('PA'),
            target_byte_value=('0x%02x' % b) if b is not None else None)
        pref4 = {sym.get('cold_mix_pc%d' % j) for j in range(17)} | \
                {sym.get('cold_cons_pc%d' % j) for j in range(17)} | \
                {sym.get('fix_cons_pc%d' % j) for j in range(17)}
        st.update({k: v for k, v in consumer_block(
            ev, prod, prod.get('data64'), prefer=pref4).items()
            if not k.startswith('_')})
    else:
        faulted = None
        st['cpu_load_packet_received'] = stage(UNKNOWN, rule)
        st.update({k: v for k, v in consumer_block(ev, None).items()
                   if not k.startswith('_')})
    if ctx == 'C03':
        st['value_overwritten'] = stage(
            UNKNOWN, 'BLOCKED_NO_LEGAL_CANCEL: no legal writeBuffer '
            'cancellation/override event exists')
        st['value_recovered'] = stage(
            UNKNOWN, 'BLOCKED_NO_LEGAL_CANCEL: recovery would require '
            'a queue-level override not present in the protocol')
    else:
        st['value_overwritten'] = stage(
            NA, 'no overwrite design in context')
        st['value_recovered'] = stage(
            NA, 'no overwrite design in context')
    st['_wb_chain'] = inj_brief = ([inj] if inj else []) + enq[:1] + snd[:1] \
        + mctrl[:1] + memw[:1]
    st['_cold_read'] = cold[:1] + cold_corrupt[:1]
    st['_faulted'] = faulted
    return st, prod, faulted, None


def eval_m006(sample, ev, ctrl_ev, inj, man):
    rec = man.get((sample['ModelID'], sample['ContextID']), {})
    sym, meta = rec.get('symbols', {}), rec.get('meta', {})
    st = {}
    st['fault_applied'] = stage(TRUE if inj and inj.get('applied') == 1
                                else FALSE, 'm006_inject applied',
                                [inj] if inj else [])
    dec = [e for e in ev if e.get('Event') == 'm006_l2_victim_decision']
    selected_pa = line_of(inj.get('selected_victim_PA')) if inj else None
    st['cache_state_mutated'] = stage(
        TRUE if inj and selected_pa is not None else FALSE,
        'findVictim returns the legal substitute B instead of normal A',
        ([inj] if inj else []) + dec[:1], selected_victim_pa=selected_pa)
    aft = after(ev, inj)
    evict = [e for e in aft if e.get('Event') == 'cache_evict'
             and line_of(e.get('PA')) == selected_pa
             and e.get('Cache') == 'system.l2']
    refill = [e for e in aft if e.get('Event') == 'm006_B_refill_after_evict'
              and line_of(e.get('PA')) == selected_pa]
    probe = [e for e in aft if e.get('Event') == CPU_LOAD
             and line_of(e.get('PA')) == selected_pa]
    st['faulted_data_returned'] = stage(
        NA, 'performance-only victim substitution; no data corruption')
    st['cpu_load_packet_received'] = stage(
        TRUE if probe else UNKNOWN,
        'B probe load packet after victim substitution', probe[:1],
        dyninst=seq(probe[0]) if probe else None,
        pa=probe[0].get('PA') if probe else None)
    for k in ('consumer_operand_received', 'consumer_executed',
              'consumer_writeback', 'consumer_committed',
              'consumer_squashed'):
        st[k] = stage(NA, 'PERFORMANCE_ONLY: no corrupted data consumer')
    st['value_overwritten'] = stage(NA, 'PERFORMANCE_ONLY')
    st['value_recovered'] = stage(NA, 'PERFORMANCE_ONLY')
    st['performance_effect_observed'] = stage(
        TRUE if (evict and refill and probe) else
        (FALSE if evict else UNKNOWN),
        'B is evicted by the substituted victim, refilled, then probed',
        evict[:1] + refill[:1] + probe[:1], b_pa=selected_pa)
    st['_victim_decision'] = dec[:1]
    st['_b_evict'] = evict[:1]
    st['_b_refill'] = refill[:1]
    st['_probe'] = probe[:1]
    return st, probe[0] if probe else None, None, None


def context_gate(model, ctx, ev, st, sym):
    commits = [e for e in ev if e.get('Event') in (CCOMMIT, 'commit')]
    if model == 'CACHE-M001':
        tp = {hexint(sym.get('target_pc%d' % i)) for i in range(8)}
        cp = {hexint(sym.get('consume_pc%d' % i)) for i in range(8)} | \
             {hexint(sym.get('consume2_pc%d' % i)) for i in range(8)}
        tc = [e for e in commits if hexint(e.get('pc')) in tp]
        cc = [e for e in commits if hexint(e.get('pc')) in cp]
        if ctx == 'C03':
            oc = [e for e in commits if hexint(e.get('pc')) in
                  {hexint(sym.get('overwrite_pc%d' % i))
                   for i in range(8)}]
            ok = bool(tc and cc and oc)
        else:
            ok = bool(tc and cc)
        return (TRUE if ok else FALSE,
                'target MOVZ and caller consumer retire as dynamic '
                'instructions', (tc[:1] + cc[:1]))
    if model == 'CACHE-M002':
        loads = [e for e in ev if e.get('Event') == CPU_LOAD]
        cc = [e for e in commits
              if hexint(e.get('pc')) == hexint(sym.get('consumer_pc'))]
        ok = bool(loads and cc)
        if ctx == 'C03':
            ok = ok and bool([e for e in ev if e.get('Event') == CPU_LOAD
                              and hexint(e.get('pc')) ==
                              hexint(sym.get('reload_pc'))])
        if ctx == 'C05':
            ok = ok and bool([e for e in commits
                              if hexint(e.get('pc')) ==
                              hexint(sym.get('branch_pc'))])
        return (TRUE if ok else FALSE,
                'target load, consumer and context-specific overwrite/'
                'branch instruction are dynamically observed',
                loads[:1] + cc[:1])
    if model == 'CACHE-M003':
        if ctx == 'C03':
            ok = bool(st.get('value_recovered', {}).get('state') == TRUE)
        else:
            ok = bool(st.get('_same_gen_l2_hit')) and \
                 bool(st.get('cpu_load_packet_received', {}).get('state')
                      == TRUE)
        return (TRUE if ok else FALSE,
                'same-generation L2 hit / pre-consumption removal observed',
                st.get('_same_gen_l2_hit') or st.get('_l1_evict'))
    if model == 'CACHE-M004':
        ok = (st.get('faulted_data_returned', {}).get('state') == TRUE and
              st.get('cpu_load_packet_received', {}).get('state') == TRUE)
        return (TRUE if ok else FALSE,
                'writeback payload, backing-store view and cold CPU load '
                'are all observed', st.get('_cold_read'))
    if model == 'CACHE-M006':
        ok = bool(st.get('_victim_decision')) and bool(st.get('_probe'))
        return (TRUE if ok else FALSE,
                'victim decision, B eviction/refill and B probe observed',
                st.get('_victim_decision') or st.get('_probe'))
    return (NA, 'no context gate for model')


def masking_verdict(sample, st, oracle_diff):
    if sample['ModelID'] == 'CACHE-M006':
        return 'N/A_PERFORMANCE_ONLY', None
    if oracle_diff is None:
        return 'UNKNOWN', None
    if oracle_diff:
        return 'NOT_MASKED_SOFTWARE_VISIBLE', None
    ov = st.get('value_overwritten', {}).get('state')
    rc = st.get('value_recovered', {}).get('state')
    if ov == TRUE or rc == TRUE:
        ev = st.get('value_overwritten', {}).get('events', []) + \
             st.get('value_recovered', {}).get('events', [])
        return 'PROVEN_MASKED', ev
    return 'ORACLE_EQUAL_MASKING_UNPROVEN', None


def evaluate(sample, ctrl_run, man, cmap):
    ev = sample['events']
    ctrl_ev = ctrl_run['events'] if ctrl_run else []
    model = sample['ModelID']
    ctx = sample['ContextID']
    inj = find_injection(ev, model)
    fn = {'CACHE-M001': eval_m001, 'CACHE-M002': eval_m002,
          'CACHE-M003': eval_m003, 'CACHE-M004': eval_m004,
          'CACHE-M006': eval_m006}.get(model)
    if fn:
        st, prod, faulted, expected = fn(sample, ev, ctrl_ev, inj, man)
    else:
        st, prod, faulted, expected = {}, None, None, None
    rec = man.get((model, ctx), {})
    sym, meta = rec.get('symbols', {}), rec.get('meta', {})
    ctrl_oracle, ctrl_sid, ctrl_ver = pick_control(
        cmap, model, ctx, sample['Version'])
    f_oracle = sample['oracle']
    diff = None
    if ctrl_oracle is not None and f_oracle is not None:
        diff = (f_oracle != ctrl_oracle)
    st['software_oracle_observed'] = stage(
        TRUE if diff else (FALSE if diff is False else UNKNOWN),
        'fault guest output compared with the matched Control oracle',
        [], fault_oracle=f_oracle, control_oracle=ctrl_oracle,
        control_sample=ctrl_sid)
    if 'performance_effect_observed' not in st:
        st['performance_effect_observed'] = stage(
            NA, 'not a performance-only model')
    g1 = context_gate(model, ctx, ev, st, sym)
    ctrl_has_inj = bool(find_injection(ctrl_ev, model)) if ctrl_ev else False
    g2 = (TRUE if (inj and inj.get('applied') == 1 and not ctrl_has_inj)
          else FALSE)
    ident = bool(inj) and (line_of(inj.get('PA')) is not None or
                           inj.get('selected_victim_PA'))
    g3 = (TRUE if ident and (prod is not None or model == 'CACHE-M006')
          else (UNKNOWN if not inj else FALSE))
    if model == 'CACHE-M006':
        g4s = st.get('performance_effect_observed', {}).get('state', UNKNOWN)
        g4 = TRUE if g4s == TRUE else (FALSE if g4s == FALSE else UNKNOWN)
    else:
        op = st.get('consumer_operand_received', {}).get('state', UNKNOWN)
        ov = st.get('value_overwritten', {}).get('state', NA)
        rc = st.get('value_recovered', {}).get('state', NA)
        g4 = TRUE if (op == TRUE or ov == TRUE or rc == TRUE) else \
            (FALSE if op == FALSE else UNKNOWN)
    cseq = None
    if prod:
        cseq = seq(prod)
    ret = retirement(ev, cseq) if cseq else ([], [], [])
    g5 = TRUE if (any(ret) or model == 'CACHE-M006' and st.get('_probe')) \
        else UNKNOWN
    g6 = TRUE if (f_oracle is not None and ctrl_oracle is not None) else FALSE
    g7 = TRUE if (sample.get('returncode') == 0 and
                  os.path.exists(sample.get('trace', '')) and
                  sample.get('elf_sha256') and
                  sample.get('gem5_sha256')) else FALSE
    gates = dict(G1_workload=g1[0], G2_injection=g2, G3_identity=g3,
                 G4_consumer=g4, G5_retirement=g5, G6_oracle=g6,
                 G7_reproducibility=g7)
    gates_ev = dict(G1_workload=g1[1], G1_events=g1[2],
                    G4_consumer_rule=st.get('consumer_operand_received', {}
                                            ).get('rule'))
    mask, mask_ev = masking_verdict(sample, st, diff)
    if model == 'CACHE-M005':
        status = 'BLOCKED'
    elif sample.get('returncode') not in (0,) or sample.get('timeout'):
        status = 'EXECUTION_FAILED'
    elif not inj:
        status = 'TRACE_INCOMPLETE'
    elif model == 'CACHE-M004' and ctx == 'C03':
        status = 'BLOCKED'
    elif all(v == TRUE for v in gates.values()):
        status = 'VERIFIED_COMPLETE'
    elif g2 == TRUE and g3 == TRUE and g6 == TRUE:
        status = 'PARTIAL_EVIDENCE'
    else:
        status = 'TRACE_INCOMPLETE'
    klass = ('PERFORMANCE_ONLY' if model == 'CACHE-M006' else
             'MASKED_PROVEN' if mask == 'PROVEN_MASKED' else
             'DIRECT_PROPAGATION' if
             st.get('consumer_operand_received', {}).get('state') == TRUE
             and st.get('consumer_committed', {}).get('state') == TRUE
             else 'PARTIAL')
    return dict(stages=st, gates=gates, gates_evidence=gates_ev,
                masking=mask, masking_events=mask_ev, status=status,
                evidence_class=klass, injection=inj, producer=prod,
                faulted=faulted, expected=expected, oracle=f_oracle,
                control_oracle=ctrl_oracle, control_sample=ctrl_sid,
                control_version=ctrl_ver, oracle_diff=diff,
                actual_ordinal=actual_ordinal(ev, inj))


