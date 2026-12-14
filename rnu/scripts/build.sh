#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/_env.sh"
if [ "${1:-}" != "--workloads-only" ]; then
  ( cd "$REPO_DIR" && scons build/ARM/gem5.opt -j"${JOBS:-32}" )
fi
"$RNU_DIR/workloads/build.sh"
echo "build complete: $GEM5_BIN"
