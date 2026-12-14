#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/_env.sh"
"$RNU_DIR/scripts/run_prescan.sh"
"$RNU_DIR/scripts/run_control.sh"
"$RNU_DIR/scripts/run_fault.sh"
python3 "$RNU_DIR/scripts/classify.py"
python3 "$RNU_DIR/scripts/validate_results.py"
