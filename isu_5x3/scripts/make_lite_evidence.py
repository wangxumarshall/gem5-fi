#!/usr/bin/env python3
"""Extract dependency/resource-closed causal slices from the raw ISU traces.

The raw JSONL remains the authoritative record.  This script produces the
small, analysis-ready package: for every fault run it follows the target's
producer chain, its direct and indirect consumers, the target's complete
lifecycle, and the model-specific resource/queue lifecycle events.  For every
control timing it extracts the corresponding target chain from the matching
fault-off trace.
"""
import csv
import json
import math
import shutil
from collections import defaultdict, deque
from pathlib import Path

ROOT = Path('/home/sdc/gem5-fi-ISU')
RES = ROOT / 'results/ISU_5x3_Final'
PKG = RES / 'ISU_5x3_Propagation_Evidence_Lite'
MODELS = ['M001', 'M002', 'M003', 'M004']
CONTEXTS = ['C01', 'C02', 'C03', 'C04', 'C05']
TIMINGS = ['T01', 'T02', 'T03']
MAX_CHAIN = 256
MAX_EVENTS = 4000


def load_events(path):
    evs = []
    with open(path, 'r', errors='replace') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                evs.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return evs


def index_events(evs):
    by_seq = defaultdict(list)
    insert_by_seq = {}
    dest_index = defaultdict(list)
    src_index = defaultdict(list)
    by_type = defaultdict(list)
    for e in evs:
        t = e.get('event_type')
        by_type[t].append(e)
        seq = e.get('dyn_inst_seq')
        if seq is not None:
            by_seq[seq].append(e)
        if t == 'iq_insert':
            insert_by_seq[seq] = e
            for d in e.get('phys_dest', []) or []:
                if isinstance(d, dict) and d.get('flat') is not None:
                    dest_index[d['flat']].append(e)
            for s in e.get('phys_src', []) or []:
                if isinstance(s, dict) and s.get('flat') is not None:
                    src_index[s['flat']].append(seq)
    return by_seq, insert_by_seq, dest_index, src_index, by_type


def latest_producer(seq, flat, insert_by_seq, dest_index):
    me = insert_by_seq.get(seq)
    if not me:
        return None
    mt = me.get('tick', 0)
    cand = [e for e in dest_index.get(flat, [])
            if e.get('dyn_inst_seq') != seq and e.get('tick', 0) <= mt]
    if not cand:
        return None
    # Latest dynamic producer before this insertion.
    return max(cand, key=lambda e: (e.get('tick', 0), e.get('dyn_inst_seq', 0)))


def extract_slice(evs, target_seq, model, fault=False, timing=None):
    by_seq, insert_by_seq, dest_index, src_index, by_type = index_events(evs)
    if target_seq not in insert_by_seq:
        return None, {'error': 'target seq has no iq_insert'}
    chain = set([target_seq])
    upstream_edges = []
    downstream_edges = []
    trunc = {'upstream': False, 'downstream': False}

    # Upstream producer closure.
    q = deque([(target_seq, 0)])
    while q:
        seq, depth = q.popleft()
        if depth >= 12:
            trunc['upstream'] = True
            continue
        ie = insert_by_seq.get(seq)
        if not ie:
            continue
        for s in ie.get('phys_src', []) or []:
            flat = s.get('flat') if isinstance(s, dict) else None
            if flat is None:
                continue
            pe = latest_producer(seq, flat, insert_by_seq, dest_index)
            if not pe:
                continue
            pseq = pe.get('dyn_inst_seq')
            upstream_edges.append((pseq, seq, flat))
            if pseq not in chain:
                chain.add(pseq)
                if len(chain) >= MAX_CHAIN:
                    trunc['upstream'] = True
                    q.clear()
                    break
                q.append((pseq, depth + 1))

    # Downstream consumer closure (direct and indirect).
    q = deque([(target_seq, 0)])
    while q:
        seq, depth = q.popleft()
        if depth >= 16:
            trunc['downstream'] = True
            continue
        ie = insert_by_seq.get(seq)
        if not ie:
            continue
        for d in ie.get('phys_dest', []) or []:
            flat = d.get('flat') if isinstance(d, dict) else None
            if flat is None:
                continue
            for cseq in src_index.get(flat, []):
                if cseq is None or cseq <= seq or cseq in chain:
                    continue
                ce = insert_by_seq.get(cseq)
                if not ce:
                    continue
                # Only a consumer after the producer in dynamic order.
                if ce.get('tick', 0) < ie.get('tick', 0):
                    continue
                downstream_edges.append((seq, cseq, flat))
                chain.add(cseq)
                if len(chain) >= MAX_CHAIN:
                    trunc['downstream'] = True
                    q.clear()
                    break
                q.append((cseq, depth + 1))

    # Sibling consumers of the target's source producer (M002 other-consumer
    # evidence and M001 producer fanout).
    sie = insert_by_seq.get(target_seq)
    target_src_flats = [s.get('flat') for s in (sie.get('phys_src', []) or [])
                        if isinstance(s, dict) and s.get('flat') is not None]
    siblings = set()
    for flat in target_src_flats:
        for cseq in src_index.get(flat, []):
            if cseq != target_seq and cseq in insert_by_seq:
                siblings.add(cseq)
    for cseq in list(siblings)[:64]:
        chain.add(cseq)

    # Include all events for chain instructions.
    chosen = []
    for seq in chain:
        chosen.extend(by_seq.get(seq, []))

    # Target-only eligible event plus run envelope and model lifecycle.
    # Do NOT include all 1000+ eligible events of the run: they are not part
    # of this target's causal slice and only inflate the package.
    include_types = ['run_start', 'run_end', 'fault_inject']
    if model == 'M001':
        include_types += ['m001_s_p_compare']
    elif model == 'M002':
        include_types += ['wake_release', 'wake_release_cancel']
    elif model == 'M003':
        include_types += ['select_skip', 'select_reselect']
    elif model == 'M004':
        include_types += ['m004_activation']
    for t in include_types:
        chosen.extend(by_type.get(t, []))
    for e in by_type.get('eligible_event', []):
        if e.get('dyn_inst_seq') == target_seq:
            chosen.append(e)

    # Target FU and target-chain FU lifecycle.
    chain_fu = set()
    for e in chosen:
        if e.get('event_type') in ('fu_grant', 'fu_complete', 'fu_free',
                                   'm004_activation'):
            fu = e.get('granted_fu_id')
            if fu is not None and fu >= 0:
                chain_fu.add(fu)
    fi = (by_type.get('fault_inject') or [{}])[0]
    target_tick = (insert_by_seq.get(target_seq) or {}).get('tick', 0)
    commit_evs = [e for e in by_seq.get(target_seq, []) if e.get('event_type') == 'commit']
    end_tick = commit_evs[0].get('tick', target_tick + 100000) if commit_evs else target_tick + 100000
    # Bounded resource-competition context: keep the FU events during the
    # target lifetime plus the nearest 8 same-FU events before/after it.
    # This is resource context, not the data-dependency chain (which is
    # complete above).  The bound is recorded in metadata.
    resource_candidates = []
    for t in ('fu_grant', 'fu_complete', 'fu_free'):
        for e in by_type.get(t, []):
            if e.get('granted_fu_id') in chain_fu:
                resource_candidates.append(e)
    resource_candidates.sort(key=lambda e: e.get('event_id', 0))
    during = [e for e in resource_candidates
              if target_tick <= e.get('tick', 0) <= end_tick]
    before = [e for e in resource_candidates
              if e.get('tick', 0) < target_tick][-8:]
    after = [e for e in resource_candidates
             if e.get('tick', 0) > end_tick][:8]
    resource_kept = before + during + after
    chosen.extend(resource_kept)

    # All squash events in the target's ROI (branch/recovery evidence).
    for e in by_type.get('squash', []):
        if target_tick - 2000 <= e.get('tick', 0) <= end_tick + 5000:
            chosen.append(e)

    # Deduplicate by event_id; keep original order.
    uniq = {}
    for e in chosen:
        eid = e.get('event_id')
        if eid is None:
            key = (e.get('event_type'), e.get('tick'), e.get('dyn_inst_seq'))
        else:
            key = eid
        uniq[key] = e
    out = sorted(uniq.values(), key=lambda e: e.get('event_id', 0))
    truncated_events = False
    resource_truncated = len(resource_candidates) > len(resource_kept)
    if len(out) > MAX_EVENTS:
        # Critical evidence is never dropped: target/chain lifecycle,
        # model lifecycle, and target eligible/fault events come first.
        critical_types = {'run_start', 'run_end', 'fault_inject',
                          'eligible_event', 'm001_s_p_compare',
                          'wake_release', 'wake_release_cancel',
                          'select_skip', 'select_reselect',
                          'm004_activation', 'squash'}
        chain_ids = {e.get('event_id') for e in chosen
                     if e.get('dyn_inst_seq') in chain}
        def priority(e):
            if e.get('event_type') in critical_types:
                return 0
            if e.get('event_id') in chain_ids:
                return 1
            return 2
        out = sorted(out, key=lambda e: (priority(e), e.get('event_id', 0)))[:MAX_EVENTS]
        out = sorted(out, key=lambda e: e.get('event_id', 0))
        truncated_events = True

    meta = {
        'target_seq': target_seq,
        'chain_seq_count': len(chain),
        'event_count': len(out),
        'chain_seqs': sorted(chain),
        'upstream_edges': upstream_edges,
        'downstream_edges': downstream_edges,
        'sibling_consumers': sorted(siblings),
        'truncated_chain': trunc,
        'truncated_events': truncated_events,
        'resource_events_truncated': resource_truncated,
        'resource_events_kept': len(resource_kept),
        'model': model,
        'fault': bool(fault),
        'timing': timing,
        'target_insert': insert_by_seq.get(target_seq),
        'fault_inject': fi,
    }
    return out, meta


def write_slice(outdir, events, meta, raw_trace, summary):
    outdir.mkdir(parents=True, exist_ok=True)
    with open(outdir / 'events.jsonl', 'w') as f:
        for e in events:
            f.write(json.dumps(e, separators=(',', ':')) + '\n')
    meta = dict(meta)
    meta['raw_trace'] = str(raw_trace)
    meta['summary'] = summary
    (outdir / 'metadata.json').write_text(json.dumps(meta, indent=2))
    (outdir / 'summary.json').write_text(json.dumps(summary, indent=2))


def ordinals(n):
    if n < 3:
        return None
    t = [max(1, min(n, math.ceil(p * n))) for p in (0.1, 0.5, 0.9)]
    return t if len(set(t)) == 3 else None


def main():
    if PKG.exists():
        shutil.rmtree(PKG)
    for d in ['00_Experiment_Plan', '01_Execution_Summary',
              '02_M001_Evidence', '03_M002_Evidence', '04_M003_Evidence',
              '05_M004_Evidence', '06_Control_Evidence', '07_Workload_Source',
              '08_Fault_and_Trace_Hooks', '09_Oracle_Results',
              '10_Evidence_Index']:
        (PKG / d).mkdir(parents=True, exist_ok=True)

    ctrls = {(r['model'], r['context']): r for r in
             json.loads((RES / '04_Control_Baselines/controls_summary.json').read_text())}
    faults = json.loads((RES / '06_Fault_Experiments/faults_summary.json').read_text())
    timing_rows = list(csv.DictReader(open(RES / '05_Eligible_Event_Prescan/timing_map.csv')))
    timing_map = {r['run_id']: r for r in timing_rows}
    status = {r['run_id']: r for r in
              csv.DictReader(open(RES / '11_Reports/terminal_classification.csv'))}

    manifest = []
    audit = []

    # Fault slices.
    for f in faults:
        if f.get('status') == 'BLOCKED':
            continue
        m, c, t = f['model'], f['context'], f['timing']
        raw = Path(f['outdir']) / 'isu_trace.jsonl'
        evs = load_events(raw)
        fi = next((e for e in evs if e.get('event_type') == 'fault_inject'), None)
        if not fi:
            audit.append({'run_id': f['run_id'], 'missing': 'fault_inject'})
            continue
        target = fi.get('dyn_inst_seq')
        events, meta = extract_slice(evs, target, m, fault=True, timing=t)
        outdir = PKG / f'{2+MODELS.index(m):02d}_{m}_Evidence' / c / t
        summary = {
            'run_id': f['run_id'], 'model': m, 'context': c, 'timing': t,
            'fault_enabled': True,
            'N': ctrls[(m, c)]['eligible_n'],
            'planned_ordinal': f.get('ordinal'),
            'actual_ordinal': fi.get('eligible_ordinal'),
            'actual_event_id': fi.get('event_id'),
            'event_fingerprint': timing_map.get(f['run_id'], {}).get('event_fingerprint'),
            'target_seq': target, 'target_pc': fi.get('pc'),
            'fault_operation': {
                'M001': 'one indexed IQ-local markSrcRegReady before addToDependents',
                'M002': 'defer target SIMD markSrcRegReady+addIfReady by 4 CPU cycles',
                'M003': 'skip one ready-candidate traversal without queue/FU mutation',
                'M004': 'local IntAlu FU request -> IntMult; SharedIntAluMult grant',
            }[m],
            'terminal': status.get(f['run_id'], {}).get('terminal'),
            'app_result': f.get('app_result'),
            'oracle_expected': f.get('oracle_expected'),
            'oracle_ok': f.get('oracle_ok'),
            'returncode': f.get('returncode'),
            'raw_trace': str(raw),
        }
        write_slice(outdir, events, meta, raw, summary)
        manifest.append({
            'run_id': f['run_id'], 'kind': 'fault', 'model': m,
            'context': c, 'timing': t,
            'evidence_file': str((outdir / 'events.jsonl').relative_to(PKG)),
            'metadata_file': str((outdir / 'metadata.json').relative_to(PKG)),
            'raw_trace': str(raw),
            'target_seq': target, 'event_count': len(events),
            'planned_ordinal': f.get('ordinal'),
            'actual_ordinal': fi.get('eligible_ordinal'),
            'terminal': summary['terminal'],
            'oracle_ok': f.get('oracle_ok'),
        })
        audit.append({
            'run_id': f['run_id'], 'kind': 'fault', 'model': m,
            'context': c, 'timing': t, 'target_seq': target,
            'event_count': len(events),
            'chain_seq_count': meta.get('chain_seq_count'),
            'truncated_chain': meta.get('truncated_chain'),
            'truncated_events': meta.get('truncated_events'),
            'has_fault_inject': any(e.get('event_type') == 'fault_inject' for e in events),
            'has_iq_insert': any(e.get('event_type') == 'iq_insert' for e in events),
            'has_operand_read': any(e.get('event_type') == 'operand_read' for e in events),
            'has_execute_done': any(e.get('event_type') == 'execute_done' for e in events),
            'has_writeback': any(e.get('event_type') == 'writeback' for e in events),
            'has_commit': any(e.get('event_type') == 'commit' for e in events),
            'has_squash': any(e.get('event_type') == 'squash' for e in events),
            'model_events': {
                'M001': sum(1 for e in events if e.get('event_type') == 'm001_s_p_compare'),
                'M002': sum(1 for e in events if e.get('event_type') in ('wake_release', 'wake_release_cancel')),
                'M003': sum(1 for e in events if e.get('event_type') in ('select_skip', 'select_reselect')),
                'M004': sum(1 for e in events if e.get('event_type') in ('m004_activation', 'fu_grant', 'fu_complete', 'fu_free')),
            }[m],
        })

    # Control slices: one per (M,C,T), target selected by the same ordinal.
    for m in MODELS:
        for c in CONTEXTS:
            ctrl = ctrls[(m, c)]
            raw = Path(ctrl['outdir']) / 'isu_trace.jsonl'
            evs = load_events(raw)
            _, _, _, _, by_type = index_events(evs)
            elig = by_type.get('eligible_event', [])
            by_ord = {e.get('eligible_ordinal'): e for e in elig}
            t = ordinals(ctrl['eligible_n'])
            if not t:
                continue
            for timing, ordv in zip(TIMINGS, t):
                ev = by_ord.get(ordv)
                if not ev:
                    audit.append({'run_id': f'CTRL-{m}-{c}-{timing}',
                                  'missing': f'eligible ordinal {ordv}'})
                    continue
                target = ev.get('dyn_inst_seq')
                events, meta = extract_slice(evs, target, m, fault=False,
                                             timing=timing)
                outdir = PKG / '06_Control_Evidence' / m / c / timing
                summary = {
                    'run_id': ctrl['run_id'], 'model': m, 'context': c,
                    'timing': timing, 'fault_enabled': False,
                    'N': ctrl['eligible_n'], 'planned_ordinal': ordv,
                    'actual_ordinal': ev.get('eligible_ordinal'),
                    'actual_event_id': ev.get('event_id'),
                    'event_fingerprint': ev.get('event_fingerprint'),
                    'target_seq': target, 'target_pc': ev.get('pc'),
                    'terminal': 'CONTROL', 'app_result': ctrl.get('app_result'),
                    'oracle_expected': ctrl.get('oracle_expected'),
                    'oracle_ok': ctrl.get('oracle_ok'),
                    'raw_trace': str(raw),
                }
                write_slice(outdir, events, meta, raw, summary)
                manifest.append({
                    'run_id': f'CTRL-{m}-{c}-{timing}', 'kind': 'control',
                    'model': m, 'context': c, 'timing': timing,
                    'evidence_file': str((outdir / 'events.jsonl').relative_to(PKG)),
                    'metadata_file': str((outdir / 'metadata.json').relative_to(PKG)),
                    'raw_trace': str(raw),
                    'target_seq': target, 'event_count': len(events),
                    'planned_ordinal': ordv,
                    'actual_ordinal': ev.get('eligible_ordinal'),
                    'terminal': 'CONTROL', 'oracle_ok': ctrl.get('oracle_ok'),
                })
                audit.append({
                    'run_id': f'CTRL-{m}-{c}-{timing}', 'kind': 'control',
                    'model': m, 'context': c, 'timing': timing,
                    'target_seq': target, 'event_count': len(events),
                    'chain_seq_count': meta.get('chain_seq_count'),
                    'truncated_chain': meta.get('truncated_chain'),
                    'truncated_events': meta.get('truncated_events'),
                    'has_fault_inject': False,
                    'has_iq_insert': any(e.get('event_type') == 'iq_insert' for e in events),
                    'has_operand_read': any(e.get('event_type') == 'operand_read' for e in events),
                    'has_execute_done': any(e.get('event_type') == 'execute_done' for e in events),
                    'has_writeback': any(e.get('event_type') == 'writeback' for e in events),
                    'has_commit': any(e.get('event_type') == 'commit' for e in events),
                    'has_squash': any(e.get('event_type') == 'squash' for e in events),
                    'model_events': 0,
                })

    # Manifest/audit CSVs.
    fields = ['run_id', 'kind', 'model', 'context', 'timing',
              'evidence_file', 'metadata_file', 'raw_trace', 'target_seq',
              'event_count', 'planned_ordinal', 'actual_ordinal', 'terminal',
              'oracle_ok']
    with open(PKG / '10_Evidence_Index/Evidence_Manifest.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(manifest)

    afields = ['run_id', 'kind', 'model', 'context', 'timing', 'target_seq',
               'event_count', 'chain_seq_count', 'truncated_chain',
               'truncated_events', 'has_fault_inject', 'has_iq_insert',
               'has_operand_read', 'has_execute_done', 'has_writeback',
               'has_commit', 'has_squash', 'model_events']
    with open(PKG / '10_Evidence_Index/Evidence_Completeness.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=afields)

        w.writeheader()
        w.writerows([{k: r.get(k) for k in afields} for r in audit])

    print(f'fault/control slices: {len(manifest)}')
    print(f'package: {PKG}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
