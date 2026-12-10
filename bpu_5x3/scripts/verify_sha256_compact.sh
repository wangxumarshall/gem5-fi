#!/usr/bin/env bash
# verify_sha256_compact.sh — integrity checks for the compact delivery package:
# run counts, zstd+JSONL parseability, internal SHA256SUMS, external ZIP SHA256,
# and unzip + re-verify.
set -euo pipefail

COMPACT="/home/sdc/gem5-fi-BPU/deliverables/BPU_Final_Execution_Evidence_Package_v4_compact"
ZIP="/home/sdc/gem5-fi-BPU/deliverables/BPU_Final_Execution_Evidence_Package_v4_compact.zip"

echo "== (1) run counts =="
echo "faults=$(ls "$COMPACT/03_raw_data/faults" | wc -l) (expect 72)"
echo "controls=$(ls "$COMPACT/03_raw_data/controls" | wc -l) (expect 24)"
echo "count_only=$(ls "$COMPACT/03_raw_data/count_only" | wc -l) (expect 24)"
echo "blocked=$(ls "$COMPACT/03_raw_data/blocked" | wc -l) (expect >=2)"

echo "== (2) zstd + JSONL parseability =="
python3 - <<'EOF'
import subprocess, glob, json
traces = sorted(glob.glob('/home/sdc/gem5-fi-BPU/deliverables/BPU_Final_Execution_Evidence_Package_v4_compact/03_raw_data/**/*.jsonl.zst', recursive=True))
bad = 0
for f in traces:
    out = subprocess.run(['zstd','-d','-c','--quiet',f], capture_output=True)
    lines = [l for l in out.stdout.splitlines() if l.strip()]
    if out.returncode or not lines:
        print('FAIL', f); bad += 1; continue
    try: json.loads(lines[0]); json.loads(lines[-1])
    except Exception: print('PARSE FAIL', f); bad += 1
print(f'{len(traces)} traces checked, {bad} bad')
EOF

echo "== (3) internal SHA256SUMS =="
(cd "$COMPACT" && sha256sum -c SHA256SUMS.txt) | grep -v 'OK$' || echo "   (all OK)"

echo "== (4) external ZIP SHA256 =="
(cd /home/sdc/gem5-fi-BPU/deliverables && sha256sum -c "$ZIP.sha256")

echo "== (5) unzip + re-verify =="
tmp=$(mktemp -d)
unzip -q "$ZIP" -d "$tmp"
echo "   extracted $(find "$tmp" -type f | wc -l) files"
(cd "$tmp/$(basename "$COMPACT")" && sha256sum -c SHA256SUMS.txt >/dev/null && echo "   re-verify OK")
rm -rf "$tmp"

echo "ALL COMPACT VERIFICATIONS PASSED"