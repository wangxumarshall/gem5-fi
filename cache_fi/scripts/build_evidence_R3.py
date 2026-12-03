#!/usr/bin/env python3
# R3 evidence indexes and causal edges. See r3_eval.py for stage rules.
import csv
import json
import os

from r3_common import (ROOT, OUT, MODELS, CTXS, TIMINGS, VERSIONS,
                       TRUE, FALSE, UNKNOWN, NA, discover, load_symbols,
                       control_oracle_map, pick_control, line_of, hexint,
                       after, eid, event_brief, find_injection,
                       actual_ordinal)
from r3_eval import (evaluate, seq, CPU_LOAD, SRC_READ, LWRITE, CWRITE,
                     CCOMMIT, CSQUASH)

os.makedirs(OUT, exist_ok=True)


def wcsv(name, rows):
    if not rows:
        return None
    path = os.path.join(OUT, name)
    with open(path, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()),
                           extrasaction='ignore')
        w.writeheader()
        for r in rows:
            w.writerow(r)
    return path


def run_end(ev):
    return next((e for e in ev if e.get('Event') == 'run_end'), {})


def sample_row(r, ev):
    end = run_end(ev)
    inj = find_injection(ev, r['ModelID'])
    return dict(
        SampleRunID=r['SampleRunID'], Version=r['Version'], Kind=r['Kind'],
        ModelID=r['ModelID'], ContextID=r['ContextID'],
        TimingID=r['TimingID'], N_actual=end.get('eligible_total'),
        Ordinal_planned=r['meta'].get('ordinal'),
        Ordinal_actual=actual_ordinal(ev, inj),
        applied_total=end.get('applied_total', 0),
        oracle=r.get('oracle'), returncode=r.get('returncode'),
        timeout=r.get('timeout'), elf_sha256=r.get('elf_sha256'),
        config_sha256=r.get('config_sha256'),
        gem5_sha256=r.get('gem5_sha256'),
        trace=os.path.join(r['path'], 'trace.jsonl'),
        stdout=os.path.join(r['path'], 'stdout.txt'),
        meta=os.path.join(r['path'], 'meta.json'),
        m5out=os.path.join(r['path'], 'm5out'),
        PackageTrace=os.path.relpath(os.path.join(r['path'], 'trace.jsonl'),
                                     ROOT),
        PackageStdout=os.path.relpath(os.path.join(r['path'], 'stdout.txt'),
                                      ROOT),
        PackageMeta=os.path.relpath(os.path.join(r['path'], 'meta.json'),
                                    ROOT),
        PackageM5out=os.path.relpath(os.path.join(r['path'], 'm5out'), ROOT))


def event_row(r, e):
    return dict(
        SampleRunID=r['SampleRunID'], Version=r['Version'],
        Kind=r['Kind'], ModelID=r['ModelID'], ContextID=r['ContextID'],
        TimingID=r['TimingID'], EventID=e.get('EventID'),
        ParentEventID=e.get('ParentEventID'), Event=e.get('Event'),
        Tick=e.get('Tick'), Cache=e.get('Cache'), PA=e.get('PA'),
        Set=e.get('Set'), Way=e.get('Way'),
        line_epoch=e.get('line_epoch'), eligible=e.get('eligible'),
        Ordinal=e.get('Ordinal'), applied=e.get('applied'),
        DynInstSeqNum=e.get('DynInstSeqNum'), pc=e.get('pc'),
        disasm=e.get('disasm'), RequestID=e.get('RequestID'),
        PacketID=e.get('PacketID'),
        target_byte=e.get('target_byte'),
        target_byte_in_pkt=e.get('target_byte_in_pkt'),
        target_byte_value=e.get('target_byte_value'),
        same_generation=e.get('same_generation'),
        dest_phys_reg=e.get('dest_phys_reg', e.get('phys_reg')),
        src_phys_reg=e.get('src_phys_reg'),
        src_value=e.get('src_value'), new=e.get('new'),
        data64=e.get('data64'))


KEY = ('run_end', 'run_summary', 'm001_inject', 'm002_inject',
       'm003_inject', 'm004_inject', 'm005_inject_skip', 'm006_inject',
       'm001_inject_returned_to_fetch', 'm001_fetch_response',
       'm002_data_returned', 'm003_mshr_blk_corrupt',
       'm003_l2_hit_corrupt_block', 'm003_l2_hit_faultline',
       'm003_response_target_byte', 'm004_cold_read_corrupt',
       'm004_cold_read_source', 'm004_backing_store_write',
       'm005_post_read_old_l1d', 'm006_B_refill_after_evict',
       'm006_l2_victim_decision', 'cpu_load_packet_received',
       'cpu_load_access', 'cpu_src_read', 'load_result_writeback',
       'consumer_writeback', 'cpu_commit', 'cpu_squash_inst', 'commit',
       'squash', 'cache_evict', 'line_fill', 'cache_hit', 'cache_miss',
       'm004_writebuffer_enqueue', 'm004_writebuffer_send',
       'm004_memctrl_accept', 'm006_probe_read')


def main():
    runs = discover()
    man = load_symbols()
    cmap = control_oracle_map(runs)
    sample_rows = [sample_row(r, r['events']) for r in runs]
    elig, evidx = [], []
    for r in runs:
        for e in r['events']:
            if r['Version'] == 'R3' or e.get('Event') in KEY or \
                    e.get('eligible') == 1 or e.get('applied') == 1:
                evidx.append(event_row(r, e))
            if e.get('eligible') == 1:
                elig.append(dict(
                    SampleRunID=r['SampleRunID'], Version=r['Version'],
                    ModelID=r['ModelID'], ContextID=r['ContextID'],
                    TimingID=r['TimingID'],
                    EligibleEventID=e.get('EventID'),
                    Ordinal=e.get('Ordinal'), PA=e.get('PA'),
                    Cache=e.get('Cache'), Set=e.get('Set'),
                    Way=e.get('Way'), line_epoch=e.get('line_epoch')))
    wcsv('SampleRun_Index_R3.csv', sample_rows)
    wcsv('Eligible_Events_R3.csv', elig)
    wcsv('Event_Index_R3.csv', evidx)
    results = {}
    for r in runs:
        if r['Kind'] != 'fault':
            continue
        ctrl = None
        _cval, csid, _cver = pick_control(cmap, r['ModelID'],
                                          r['ContextID'], r['Version'])
        for x in runs:
            if x['SampleRunID'] == csid:
                ctrl = x
                break
        results[r['SampleRunID']] = evaluate(r, ctrl, man, cmap)
    with open(os.path.join(OUT, '_results.json'), 'w') as f:
        json.dump({k: {kk: (vv if kk not in ('stages', 'injection',
                                            'producer') else
                           (vv if not isinstance(vv, dict) else
                            {a: b for a, b in vv.items()
                             if a != 'events'}))
                       for kk, vv in v.items()}
                   for k, v in results.items()}, f, indent=1,
                  default=str)
    return runs, man, cmap, results, sample_rows


if __name__ == '__main__':
    runs, man, cmap, results, sample_rows = main()
    print('runs', len(runs), 'results', len(results))
