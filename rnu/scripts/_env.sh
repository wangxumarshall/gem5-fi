# Shared paths for the RNU minimal repository. Source this file.
RNU_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
REPO_DIR=$(cd "$RNU_DIR/.." && pwd)
GEM5_BIN=${GEM5_BIN:-$REPO_DIR/build/ARM/gem5.opt}
CONFIG=$REPO_DIR/configs/rnu_se.py
RUNS=${RUNS:-$RNU_DIR/runs}
ELF_DIR=$RNU_DIR/workloads/elf
TIMEOUT_S=${RNU_TIMEOUT:-180}
