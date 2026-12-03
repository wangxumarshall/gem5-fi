#!/usr/bin/env python3
# Produce all R3 evidence indexes and the corrective-action matrix.
import csv
import json
import os

import build_evidence_R3 as B
import r3_report as R
from r3_common import (OUT, ROOT, MODELS, CTXS, TIMINGS, TRUE, FALSE,
                       sha256)
from r3_edges import causal
from r3_eval import CPU_LOAD

R.MAN = B.load_symbols()
runs, man, cmap, results, sample_rows = B.main()
by = {r['SampleRunID']: r for r in runs}
R.consumption(runs, results)
R.comparison(runs, results)
R.prf_edges(runs, results)
R.commit_squash(runs, results)
R.masking_rows(runs, results)
R.acceptance(runs, results)

edges = causal(runs, results, man)
with open(os.path.join(OUT, 'Causal_Edges_R3.jsonl'), 'w') as f:
    for e in edges:
        f.write(json.dumps(e) + '\n')

# Context validation matrix
rows = []
for m in MODELS:
    for c in CTXS:
        rec = man.get((m, c), {})
        ctrl = next((r for r in runs if r['Version'] == 'R3'
                     and r['Kind'] == 'control' and r['ModelID'] == m
                     and r['ContextID'] == c), None)
        if m == 'CACHE-M005' or ctrl is None:
            rows.append(dict(ModelID=m, ContextID=c,
                             Source=(rec or {}).get('source'),
                             SourceSHA256='', ELFSHA256='',
                             SourceDiffVsC01='',
                             ControlSampleRunID=(ctrl or {}).get(
                                 'SampleRunID'),
                             N='', ControlGate=FALSE,
                             DynamicEvidence='',
                             Status='BLOCKED_NO_DUAL_CORE_CHECKPOINT'
                             if m == 'CACHE-M005' else 'NO_R3_CONTROL'))
            continue
        g = R.control_validation(ctrl)
        ev = ctrl['events']
        dyn = ' '.join('%s=%d' % (n, sum(1 for e in ev
                                         if e.get('Event') == n))
                       for n in ('m001_inject', 'm002_inject',
                                 'm003_l2_fill_install', 'cache_hit',
                                 'cpu_load_packet_received',
                                 'cpu_store_access',
                                 'm006_l2_victim_decision',
                                 'cache_evict'))
        rows.append(dict(
            ModelID=m, ContextID=c, Source=(rec or {}).get('source'),
            SourceSHA256=sha256((rec or {}).get('source', '')),
            ELFSHA256=(rec or {}).get('sha256', ''),
            SourceDiffVsC01=('DIFFERENT' if m == 'CACHE-M006' and c == 'C02'
                             and sha256((rec or {}).get('source', '')) !=
                             sha256(man.get((m, 'C01'), {}).get(
                                 'source', '')) else
                             'SAME' if m == 'CACHE-M006' and c == 'C02'
                             else ''),
            ControlSampleRunID=ctrl['SampleRunID'],
            N=B.run_end(ev).get('eligible_total'),
            ControlGate=g['gate'], DynamicEvidence=dyn,
            Status=g['status']))
with open(os.path.join(OUT, 'Context_Validation_Matrix_R3.csv'), 'w',
          newline='') as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)

print('runs', len(runs), 'fault results', len(results),
      'causal edges', len(edges))
