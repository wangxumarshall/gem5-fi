#!/usr/bin/env bash
# Build gem5 (ARM, RUBY/CHI). Requires Python 3.11 (SE configs use PEP 604).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYCFG="${PYTHON_CONFIG:-/opt/python3.11/bin/python3.11-config}"
cd "$ROOT/gem5"
PYTHON_CONFIG="$PYCFG" scons build/ARM/gem5.opt -j "$(nproc)" "$@"
echo "built: $ROOT/gem5/build/ARM/gem5.opt"
