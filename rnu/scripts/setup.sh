#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/_env.sh"
for t in scons python3 nm timeout aarch64-openEuler-linux-gcc; do
  command -v "$t" >/dev/null || { echo "missing dependency: $t" >&2; exit 1; }
done
echo "dependencies OK"
echo "repo: $REPO_DIR"
echo "gem5 binary (after build): $GEM5_BIN"
