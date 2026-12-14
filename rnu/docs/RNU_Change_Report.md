# RNU change report — formal clean start

## 1. Baseline change

The workbook commit `226778cf…` is unrecoverable. The formal baseline is
`52c29ca7` (shared IEX/CACHE tip), chosen because it is a clean, Git-backed,
independently buildable commit used by two completed units. The IFU dirty worktree, the
LSU tip and the non-Git RF/WB tree were not used. No equivalence with the workbook
commit is asserted. See `Source_Version_Report.md`.

## 2. Rebuilt, not patched

The injector and all hooks were re-implemented on the clean baseline. Trial-package
hooks/traces/statistics were not reused as formal evidence. Workloads were regenerated
from the assembly generator and rebuilt with the same AArch64 toolchain.

## 3. Defects corrected relative to the trial packages

| Trial-package issue | Formal fix |
|---|---|
| Owner field mostly 0 | per-(class,index) epoch/owner tracking; owner set at real destination rename; ARCH_INIT/UNKNOWN explicit |
| Hidden class bug | `SimpleFreeList::classValue` is uninitialized unless CHAOS is on; the injector now uses the register's own class for epoch accounting |
| ParentEventID self/future references | emitter returns EventIDs; every parent is an earlier real event (0=ROOT); validated with `parent < id` |
| M002 malformed CSV rows | strict 20-column header + RFC-4180 quoting for type/note |
| Partial producer-consumer evidence | destination rename, actual source read, execute, writeback, commit and squash are all traced; source reads link to the producing destination event |
| M002 eligibility without committed-map proof | `M002_PRODUCER` records front X11, committed X19 and committed X11; consumer capture is directly observed |
| M003 release without reference proof | front/committed/history reference counts recorded and required zero before deferral; defer/addReg/reject/stall events recorded |
| M004 without ready/executed gate | target requires wrong-path writer executed, not committed, ready; correct-path Pwrong read is traced |
| Incomplete raw logs | every fault/control sample keeps stdout, stderr, config.ini, config.json, stats.txt; traces stored separately |

## 4. Experiment scale

20 scans, 60 faults (all applied once), 20 controls. Terminal states: 28 SDC,
15 RELEASE_DELAY_ONLY, 9 ACTIVATED_MASKED, 8 SQUASHED; no crash/hang/simulator error and
no TRACE_INCOMPLETE.

## 5. Git status

The formal source is an independent detached clone at `52c29ca7` with 9 modified files
and 3 added files (`rnu_fi.cc/hh`, `configs/rnu_se.py`). No commit, no push, no branch,
no cleanup was performed. See `Source_Patches/git_status.txt` and
`Source_Patches/0001-rnu-clean-start.patch`.
