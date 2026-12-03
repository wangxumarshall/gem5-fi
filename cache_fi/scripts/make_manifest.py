#!/usr/bin/env python3
# SHA256 manifest for every R3 evidence input and raw run.
import csv
import hashlib
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.dirname(ROOT)
OUT = os.path.join(ROOT, 'evidence_R3', 'Evidence_Manifest_R3.csv')
BASES = [
    ('evidence', os.path.join(ROOT, 'evidence_R3')),
    ('raw_r3', os.path.join(ROOT, 'results_R3')),
    ('raw_r2', os.path.join(ROOT, 'results_R2')),
    ('raw_legacy', os.path.join(ROOT, 'results')),
    ('workload_source', os.path.join(ROOT, 'workloads', 'src')),
    ('workload_elf', os.path.join(ROOT, 'workloads', 'build')),
    ('script', os.path.join(ROOT, 'scripts')),
    ('instrumentation', os.path.join(ROOT, 'source')),
    ('config', os.path.join(ROOT, 'configs')),
    ('fs', os.path.join(ROOT, 'fs')),
    ('audit', os.path.join(ROOT, 'audit')),
]
SKIP_EXT = ('.pyc',)


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


rows = []
for cat, base in BASES:
    if not os.path.isdir(base):
        continue
    for d, _, files in os.walk(base):
        for n in sorted(files):
            p = os.path.join(d, n)
            if n.endswith(SKIP_EXT) or os.path.islink(p):
                continue
            try:
                size = os.path.getsize(p)
                digest = sha256(p)
            except OSError:
                continue
            rel = os.path.relpath(p, WORK)
            pkg = rel[len('cache_fi/'):] if rel.startswith('cache_fi/') else rel
            rows.append(dict(Category=cat, Path=p, RelativePath=rel,
                             PackageRelativePath=pkg,
                             Size=size, SHA256=digest))
with open(OUT, 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)
print('manifest rows', len(rows), OUT)
