#!/usr/bin/env python3
# R3 report generation on top of build_evidence_R3.main().
import csv
import json
import os

import build_evidence_R3 as B
from r3_common import (ROOT, OUT, MODELS, CTXS, TIMINGS, TRUE, FALSE,
                       UNKNOWN, NA, hexint, line_of, event_brief, stage,
                       find_injection)
from r3_eval import (seq, CPU_LOAD, SRC_READ, LWRITE, CWRITE, CCOMMIT,
                     CSQUASH)

STAGES = ['fault_applied', 'cache_state_mutated', 'faulted_data_returned',
          'cpu_load_packet_received', 'consumer_operand_received',
          'consumer_executed', 'consumer_writeback', 'consumer_committed',
          'consumer_squashed', 'value_overwritten', 'value_recovered',
          'software_oracle_observed', 'performance_effect_observed']


def wcsv(name, rows):
    if not rows:
        return
    with open(os.path.join(OUT, name), 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()),
                           extrasaction='ignore')
        w.writeheader()
        for r in rows:
            w.writerow(r)


def st_state(res, name):
    return res['stages'].get(name, {}).get('state', NA)


def st_ev(res, name):
    d = res['stages'].get(name, {})
    return json.dumps({k: d.get(k) for k in
                       ('state', 'rule', 'events', 'dyninst', 'request_id',
                        'packet_id', 'pa', 'phys_reg', 'src_value',
                        'producer_value', 'target_byte_value',
                        'fault_oracle', 'control_oracle', 'control_sample',
                        'selected_victim_pa', 'b_pa')
                       if d.get(k) not in (None, '', [])}, sort_keys=True)


def consumption(runs, results):
    by = {r['SampleRunID']: r for r in runs}
    rows = []
    for sid, res in results.items():
        r = by[sid]
        if r['Version'] != 'R3' or r['Kind'] != 'fault':
            continue
        row = dict(SampleRunID=sid, ModelID=r['ModelID'],
                   ContextID=r['ContextID'], TimingID=r['TimingID'],
                   N=B.run_end(r['events']).get('eligible_total'),
                   PlannedOrdinal=r['meta'].get('ordinal'),
                   ActualOrdinal=res.get('actual_ordinal'),
                   Oracle=res.get('oracle'),
                   ControlOracle=res.get('control_oracle'),
                   OracleDiff=res.get('oracle_diff'),
                   InjectionEventID=(res.get('injection') or {}).get('EventID'),
                   ProducerEventID=(res.get('producer') or {}).get(
                       'EventID') if isinstance(res.get('producer'), dict)
                   else None,
                   Masking=res.get('masking'), Status=res.get('status'),
                   EvidenceClass=res.get('evidence_class'))
        for s in STAGES:
            row[s] = st_state(res, s)
            row[s + '_evidence'] = st_ev(res, s)
        rows.append(row)
    wcsv('Consumption_Evidence_Matrix_R3.csv', rows)
    return rows


def comparison(runs, results):
    by = {r['SampleRunID']: r for r in runs}
    rows = []
    for sid, res in results.items():
        r = by[sid]
        if r['Version'] != 'R3' or r['Kind'] != 'fault':
            continue
        rows.append(dict(
            SampleRunID=sid, ModelID=r['ModelID'],
            ContextID=r['ContextID'], TimingID=r['TimingID'],
            N=B.run_end(r['events']).get('eligible_total'),
            PlannedOrdinal=r['meta'].get('ordinal'),
            ActualOrdinal=res.get('actual_ordinal'),
            Applied=(res.get('injection') or {}).get('applied'),
            FaultOracle=res.get('oracle'),
            ControlOracle=res.get('control_oracle'),
            ControlSample=res.get('control_sample'),
            ControlVersion=res.get('control_version'),
            OracleDiff=res.get('oracle_diff'),
            FaultedDataReturned=st_state(res, 'faulted_data_returned'),
            ConsumerCommitted=st_state(res, 'consumer_committed'),
            Masking=res.get('masking'), Status=res.get('status')))
    wcsv('Fault_Control_Comparison_R3.csv', rows)


def prf_edges(runs, results):
    by = {r['SampleRunID']: r for r in runs}
    rows = []
    for sid, res in results.items():
        r = by[sid]
        if r['Version'] != 'R3' or r['Kind'] != 'fault':
            continue
        ev = r['events']
        inj = res.get('injection')
        t0 = inj.get('Tick', 0) if inj else 0
        wbs = [e for e in ev if e.get('Event') in (LWRITE, CWRITE)
               and e.get('Tick', 0) >= t0]
        reads = [e for e in ev if e.get('Event') == SRC_READ
                 and e.get('Tick', 0) >= t0]
        for rd in reads:
            phys = rd.get('src_phys_reg')
            cand = [w for w in wbs if w.get('dest_phys_reg') == phys
                    and w.get('Tick', 0) <= rd.get('Tick', 0)
                    and seq(w) != seq(rd)]
            if not cand:
                continue
            w = sorted(cand, key=lambda e: e.get('Tick', 0))[-1]
            match = (str(w.get('new', '')).lower() ==
                     str(rd.get('src_value', '')).lower())
            rows.append(dict(
                SampleRunID=sid, ModelID=r['ModelID'],
                ContextID=r['ContextID'], TimingID=r['TimingID'],
                ProducerEventID=w.get('EventID'),
                ProducerDynInst=seq(w), ProducerPC=w.get('pc'),
                ProducerDisasm=w.get('disasm'),
                DestPhysReg=phys, ProducerValue=w.get('new'),
                ProducerTick=w.get('Tick'),
                ConsumerEventID=rd.get('EventID'),
                ConsumerDynInst=seq(rd), ConsumerPC=rd.get('pc'),
                ConsumerDisasm=rd.get('disasm'),
                SrcPhysReg=phys, ConsumerValue=rd.get('src_value'),
                ConsumerTick=rd.get('Tick'),
                ValueMatch=TRUE if match else FALSE,
                Relation='producer_writeback->consumer_src_read',
                EvidenceBasis='renamed physical register + DynInstSeqNum',
                ConfidenceClass='DIRECT' if match else 'CORRELATED'))
    wcsv('PRF_Dependency_Evidence_R3.csv', rows)
    return rows


def commit_squash(runs, results):
    by = {r['SampleRunID']: r for r in runs}
    rows = []
    for sid, res in results.items():
        r = by[sid]
        if r['Version'] != 'R3' or r['Kind'] != 'fault':
            continue
        ev = r['events']
        seqs = set()
        for e in ev:
            if e.get('Event') in (LWRITE, CWRITE, CCOMMIT, CSQUASH):
                if seq(e):
                    seqs.add(seq(e))
            if e.get('Event') in ('commit', 'squash') and \
                    e.get('DynInstSeqNum'):
                seqs.add(e.get('DynInstSeqNum'))
        for s in sorted(seqs):
            wb = [e for e in ev if e.get('Event') in (LWRITE, CWRITE)
                  and seq(e) == s]
            cm = [e for e in ev if e.get('Event') in (CCOMMIT, 'commit')
                  and seq(e) == s]
            sq = [e for e in ev if e.get('Event') == CSQUASH and seq(e) == s]
            sq += [e for e in ev if e.get('Event') == 'squash'
                   and e.get('squashed_seq') == s and s]
            base = (wb + cm + sq)
            one = base[0] if base else {}
            state = 'COMMITTED' if cm else ('SQUASHED' if sq else
                                            'WRITEBACK_ONLY' if wb else
                                            'UNRESOLVED')
            rows.append(dict(
                SampleRunID=sid, ModelID=r['ModelID'],
                ContextID=r['ContextID'], TimingID=r['TimingID'],
                DynInstSeqNum=s, PC=one.get('pc'), Disasm=one.get('disasm'),
                WritebackEventID=wb[0].get('EventID') if wb else None,
                WritebackTick=wb[0].get('Tick') if wb else None,
                CommitEventID=cm[0].get('EventID') if cm else None,
                CommitTick=cm[0].get('Tick') if cm else None,
                SquashEventID=sq[0].get('EventID') if sq else None,
                SquashTick=sq[0].get('Tick') if sq else None,
                SquashReason=(sq[0].get('squash_reason') if sq else None),
                FinalState=state, Value=wb[0].get('new') if wb else None,
                DestPhysReg=(wb[0].get('dest_phys_reg') if wb else None)))
    wcsv('Commit_Squash_Evidence_R3.csv', rows)
    return rows


def masking_rows(runs, results):
    by = {r['SampleRunID']: r for r in runs}
    rows = []
    for sid, res in results.items():
        r = by[sid]
        if r['Version'] != 'R3' or r['Kind'] != 'fault':
            continue
        ev = res.get('masking_events') or []
        rows.append(dict(
            SampleRunID=sid, ModelID=r['ModelID'],
            ContextID=r['ContextID'], TimingID=r['TimingID'],
            Verdict=res.get('masking'), FaultOracle=res.get('oracle'),
            ControlOracle=res.get('control_oracle'),
            OracleDiff=res.get('oracle_diff'),
            FaultedDataReturned=st_state(res, 'faulted_data_returned'),
            ConsumerOperandReceived=st_state(res, 'consumer_operand_received'),
            ConsumerCommitted=st_state(res, 'consumer_committed'),
            ValueOverwritten=st_state(res, 'value_overwritten'),
            ValueRecovered=st_state(res, 'value_recovered'),
            MechanismEvents=','.join(str(x) for x in ev),
            Note=('performance-only victim substitution is not a masking '
                  'claim' if r['ModelID'] == 'CACHE-M006' else
                  'oracle equality alone is not counted as proven masking')))
    wcsv('Masking_Evidence_R3.csv', rows)
    return rows


def acceptance(runs, results):
    by = {r['SampleRunID']: r for r in runs}
    rows = []
    for r in runs:
        if r['Version'] != 'R3' or r['Kind'] != 'fault':
            continue
        res = results[r['SampleRunID']]
        g = res['gates']
        rows.append(dict(
            SampleRunID=r['SampleRunID'], ModelID=r['ModelID'],
            ContextID=r['ContextID'], TimingID=r['TimingID'],
            **g, Status=res.get('status'),
            EvidenceClass=res.get('evidence_class'),
            Oracle=res.get('oracle'),
            ControlOracle=res.get('control_oracle'),
            OracleDiff=res.get('oracle_diff'), Masking=res.get('masking'),
            G1_rule=res.get('gates_evidence', {}).get('G1_workload'),
            G4_rule=res.get('gates_evidence', {}).get('G4_consumer_rule')))
    for r in runs:
        if r['Version'] != 'R3' or r['Kind'] != 'control':
            continue
        g = control_validation(r)
        rows.append(dict(
            SampleRunID=r['SampleRunID'], ModelID=r['ModelID'],
            ContextID=r['ContextID'], TimingID='CTRL',
            G1_workload=g['gate'], G2_injection=NA, G3_identity=NA,
            G4_consumer=g['gate'], G5_retirement=g['retire'],
            G6_oracle=TRUE if r.get('oracle') else FALSE,
            G7_reproducibility=TRUE if r.get('returncode') == 0 else FALSE,
            Status=g['status'], EvidenceClass='CONTROL',
            Oracle=r.get('oracle'), ControlOracle=r.get('oracle'),
            OracleDiff=False, Masking=NA,
            G1_rule=g['rule'], G4_rule=g['rule']))
    for ctx in CTXS:
        for t in TIMINGS:
            rows.append(dict(
                SampleRunID='CACHE-M005-%s-%s-BLOCKED' % (ctx, t),
                ModelID='CACHE-M005', ContextID=ctx, TimingID=t,
                G1_workload=FALSE, G2_injection=FALSE, G3_identity=FALSE,
                G4_consumer=FALSE, G5_retirement=FALSE, G6_oracle=FALSE,
                G7_reproducibility=TRUE, Status='BLOCKED',
                EvidenceClass='BLOCKED_NO_DUAL_CORE_CHECKPOINT',
                Oracle=None, ControlOracle=None, OracleDiff=None,
                Masking=NA,
                G1_rule='no two-core userspace checkpoint available',
                G4_rule='M005 not executed; single-core SE used as substitute'))
    wcsv('Model_Acceptance_Matrix_R3.csv', rows)
    return rows


MAN = {}


def control_validation(r):
    rec = MAN.get((r['ModelID'], r['ContextID']), {}) if MAN else {}
    sym, meta = rec.get('symbols', {}), rec.get('meta', {})
    ev = r['events']
    commits = [e for e in ev if e.get('Event') in (CCOMMIT, 'commit')]
    retire = TRUE if commits else FALSE
    model, ctx = r['ModelID'], r['ContextID']
    ok = False
    rule = ''
    if model == 'CACHE-M001':
        tp = {hexint(sym.get('target_pc%d' % i)) for i in range(8)}
        cp = {hexint(sym.get('consume_pc%d' % i)) for i in range(8)}
        ok = bool([e for e in commits if hexint(e.get('pc')) in tp]) and \
            bool([e for e in commits if hexint(e.get('pc')) in cp])
        rule = 'target MOVZ and caller consumer commit'
    elif model == 'CACHE-M002':
        ld = [e for e in ev if e.get('Event') == CPU_LOAD]
        cc = [e for e in commits
              if hexint(e.get('pc')) == hexint(sym.get('consumer_pc'))]
        ok = bool(ld and cc)
        if ctx == 'C03':
            ok = ok and bool([e for e in ld
                              if hexint(e.get('pc')) ==
                              hexint(sym.get('reload_pc'))])
        rule = 'target load + consumer; C03 correct reload observed'
    elif model == 'CACHE-M003':
        lines = {line_of(e.get('PA')) for e in ev
                 if e.get('Event') == 'm003_l2_fill_install'}
        evict = {line_of(e.get('PA')) for e in ev
                 if e.get('Event') == 'cache_evict'
                 and e.get('Cache') == 'system.cpu.dcache'}
        hits = [e for e in ev if e.get('Event') == 'cache_hit'
                and e.get('Cache') == 'system.l2' and e.get('hit') == 1
                and e.get('cmd') == 'ReadSharedReq'
                and line_of(e.get('PA')) in lines]
        off3 = int(meta.get('byte_off', 0))
        loads = [e for e in ev if e.get('Event') == CPU_LOAD
                 and line_of(e.get('PA')) in lines
                 and int(e.get('pkt_offset', 0)) <= off3 <
                 int(e.get('pkt_offset', 0)) + int(e.get('size', 0))]
        if ctx == 'C03':
            ok = bool(lines) and bool(evict & lines) and bool(loads)
        else:
            ok = bool(lines & evict) and bool(hits) and len(loads) >= 4
        rule = 'L1 eviction + same-line L2 demand hit + target-byte load'
    elif model == 'CACHE-M004':
        stores = [e for e in ev if e.get('Event') == 'cpu_store_access'
                  and e.get('line_is_target') == 1]
        off4 = int(meta.get('byte_off', 0))
        loads = [e for e in ev if e.get('Event') == CPU_LOAD
                 and e.get('line_is_target') == 1
                 and int(e.get('pkt_offset', 0)) <= off4 <
                 int(e.get('pkt_offset', 0)) + int(e.get('size', 0))]
        ok = bool(stores) and bool(loads)
        rule = 'target-line store and cold load with target-byte coverage'
    elif model == 'CACHE-M006':
        dec = [e for e in ev if e.get('Event') == 'm006_l2_victim_decision']
        probes = [e for e in ev if e.get('Event') == CPU_LOAD and
                  line_of(e.get('PA')) in
                  {line_of(x) for x in
                   (r['meta'].get('cachefi', {}) or {}).get('B_PAS', [])}]
        ok = bool(dec) and bool(probes)
        rule = 'L2 victim decision and B probe loads observed'
    return dict(gate=TRUE if ok else FALSE, retire=retire,
                rule=rule, status='CONTROL_VALID' if ok else 'CONTROL_INVALID')


def _edge(rows, sid, src, dst, rel, key, basis, conf):
    if src is None or dst is None:
        return
    rows.append(dict(SampleRunID=sid, source_event_id=src,
                     target_event_id=dst, relation_type=rel,
                     correlation_key=str(key), evidence_basis=basis,
                     confidence_class=conf))


def causal(runs, results):
    by = {r['SampleRunID']: r for r in runs}
    rows = []
    for sid, res in results.items():
        r = by[sid]
        if r['Version'] != 'R3' or r['Kind'] != 'fault':
            continue
        ev = r['events']
        inj = res.get('injection')
        prod = res.get('producer') if isinstance(res.get('producer'), dict) \
            else None
        model, ctx = r['ModelID'], r['ContextID']
        sym, meta = MAN.get((model, ctx), ({}, {})) if MAN else ({}, {})
        for e in ev:
            if e.get('ParentEventID'):
                _edge(rows, sid, e.get('ParentEventID'), e.get('EventID'),
                      'explicit_parent', e.get('ParentEventID'),
                      'ParentEventID field', 'DIRECT')
        if inj:
            iline = line_of(inj.get('PA'))
            iep = inj.get('line_epoch')
            t0 = inj.get('Tick', 0)
            if model == 'CACHE-M001':
                for e in ev:
                    if e.get('Event') in ('m001_inject_returned_to_fetch',
                                          'm001_fetch_response'):
                        _edge(rows, sid, inj.get('EventID'), e.get('EventID'),
                              'inject_to_fetch_response',
                              '%s/%s' % (iline, iep),
                              'same line and I-cache generation', 'DIRECT')
                if prod:
                    _edge(rows, sid, inj.get('EventID'), prod.get('EventID'),
                          'inject_to_movz_writeback', prod.get('pc'),
                          'fetch PC + subsequent dynamic writeback',
                          'CORRELATED')
            elif model == 'CACHE-M002':
                if prod:
                    _edge(rows, sid, inj.get('EventID'), prod.get('EventID'),
                          'inject_to_cpu_load',
                          '%s/%s' % (inj.get('RequestID'),
                                     inj.get('PacketID')),
                          'RequestID/PacketID in injection and load packet',
                          'DIRECT')
            elif model == 'M003-PLACEHOLDER':
                pass
            elif model == 'CACHE-M004':
                for name, rel in (
                        ('m004_writebuffer_enqueue', 'inject_to_wb_enqueue'),
                        ('m004_writebuffer_send', 'inject_to_wb_send'),
                        ('m004_memctrl_accept', 'inject_to_memctrl'),
                        ('m004_backing_store_write', 'inject_to_backing')):
                    for e in ev:
                        if e.get('Event') != name:
                            continue
                        if line_of(e.get('PA')) != iline:
                            continue
                        conf = 'DIRECT' if (e.get('PacketID') ==
                                            inj.get('PacketID')) else \
                            'CORRELATED'
                        _edge(rows, sid, inj.get('EventID'), e.get('EventID'),
                              rel, iline, 'same PA and writeback packet',
                              conf)
            if prod:
                _edge(rows, sid, prod.get('EventID'),
                      (prod.get('EventID')), 'self_noop', '', '', 'DIRECT')
    return rows
