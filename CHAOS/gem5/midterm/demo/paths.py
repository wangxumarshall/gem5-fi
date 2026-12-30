"""Repository and run-directory locations for the midterm demo system."""
import os
from pathlib import Path

DEMO = Path(__file__).resolve().parent
MIDTERM = DEMO.parent
GEM5 = MIDTERM.parent
CHAOS = GEM5.parent
REPO = CHAOS.parent

GEM5_BIN = Path(os.environ.get("MIDTERM_GEM5",
                               str(GEM5 / "build/ARM/gem5.opt")))
RUN_PY = MIDTERM / "run.py"
WORKLOAD_DIR = DEMO / "workloads"

# Derived demo runs live outside the Git tree so raw logs/evidence are never
# committed.  Override with MIDTERM_DEMO_RUNS.
RUNS_ROOT = Path(os.environ.get("MIDTERM_DEMO_RUNS",
                                str(REPO.parent / "demo_runs")))
WORKSPACE = RUNS_ROOT / "workspace"
INDEX = RUNS_ROOT / "index.json"


def ensure_runs_root():
    RUNS_ROOT.mkdir(parents=True, exist_ok=True)
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    return RUNS_ROOT
