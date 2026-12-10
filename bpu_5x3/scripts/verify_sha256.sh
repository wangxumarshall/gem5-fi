#!/usr/bin/env bash
# verify_sha256.sh — verify SHA256SUMS.txt inside the package, verify the zip's
# external SHA256, and confirm the zip extracts cleanly.
set -euo pipefail

PKG="/home/sdc/gem5-fi-BPU/deliverables/BPU_Final_Execution_Evidence_Package_v4"
ZIP="/home/sdc/gem5-fi-BPU/deliverables/BPU_Final_Execution_Evidence_Package_v4.zip"

echo "== (1) package-internal SHA256SUMS.txt verification =="
(cd "$PKG" && sha256sum -c SHA256SUMS.txt) | tail -5
echo "OK internal"

echo "== (2) external zip SHA256 =="
(cd /home/sdc/gem5-fi-BPU/deliverables && sha256sum -c "$ZIP.sha256")

echo "== (3) zip extraction test =="
tmp=$(mktemp -d)
unzip -q "$ZIP" -d "$tmp" && echo "unzip OK ($(find "$tmp" -type f | wc -l) files extracted)"
rm -rf "$tmp"

echo "ALL VERIFICATIONS PASSED"