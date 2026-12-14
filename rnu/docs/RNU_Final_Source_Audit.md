# Source Audit — RNU formal clean start

Baseline `52c29ca7` (see `../Source_Version_Report.md`). All line numbers are in the
patched clean clone.

## 1. Hook sites

| Site | File:line | Purpose |
|---|---|---|
| source rename | `rename.cc:748-750` | pre/post `renameSrcRegs` (M001, M002 consumer) |
| destination rename | `rename.cc:764` | post `renameDestRegs` (M002 producer, M004 writer, dest tags) |
| batch end | `rename.cc:790` | M002 same-batch window boundary |
| canRename gate | `rename.cc:694` | M003 stall observation |
| squash undo | `rename.cc:1006` | M004 per-history-entry suppression |
| commit release | `rename.cc:1098` | M003 deferred `addReg` |
| mispredict signal | `rename.cc:1475` | M004 real branch-mispredict context |
| free-list pop/push | `free_list.hh:121` / `free_list.hh:96` | alloc epoch/free events |
| operand read | `dyn_inst.hh:1211` | actual source physical tag + value |
| execute / squash | `dyn_inst.cc:376` / `dyn_inst.cc:329` | execute/squash events |
| writeback | `iew.cc:1426` | writeback event (distinct from execute) |
| commit | `commit.cc:1008` | architectural commit event |

New files: `src/cpu/o3/rnu_fi.{hh,cc}`; added to `src/cpu/o3/SConscript`.
SE config: `configs/rnu_se.py` (SimpleBoard, BaseO3CPU, SE, 1 core, 2.6 GHz).

## 2. Trace schema (20 columns, strict CSV)

```
EventID,ParentEventID,EventType,Tick,Pc,Seq,Tid,Batch,Arch,Cls,Phys,Epoch,
OwnerSeq,OwnerKind,Ready,Free,Inflight,Value,Aux,Note
```

* EventID is unique per run; ParentEventID is 0 (ROOT) or an earlier EventID.
* The emitter refuses to write `ParentEventID >= EventID`; every event is validated by
  the delivery checker.
* Notes are quoted with RFC-4180 escaping; commas in notes cannot break columns.

## 3. Physical-register identity

`PhysRegId` has no epoch/owner field in gem5. The injector maintains per
(class,index): `epoch`, `owner_seq`, `owner_kind` (ARCH_INIT / INSN / UNASSIGNED /
UNKNOWN). `onAlloc` increments the **register's own class** epoch (not the free-list
object's default class), `onFree` preserves the pre-free identity, and a destination
rename sets `owner_seq = inst.seqNum`, `owner_kind = INSN`. Initial architectural
mappings are marked ARCH_INIT; undetermined owners remain UNKNOWN and are never faked.
Ready and free-list membership are queried live at each event.

## 4. Model implementations

**M001** — after both normal RAT lookups, gate on same int class, distinct tags, both
ready, neither free, different values; swap only `renamedSrcIdx(0/1)` of the target
DynInst. RAT/PRF/scoreboard/other DynInsts untouched.

**M002** — at producer dest rename, verify Pnew/Pold/Palt distinct, Palt is X19's current
mapping, ready and not free; publish front RAT[X11]=Palt for the producer's batch,
capture the consumer's actual source lookup, then restore Pnew. Direct committed-map
observation (`commitRenameMapAccess()[tid].lookup(X19)`) is recorded in the
`M002_PRODUCER` note (`committedX19=42`).

**M003** — at the normal commit release of an X11 Pold, require Pold not free,
`front_refs=0`, `committed_refs=0`, `history_refs=0` (excluding the current entry);
defer `addReg` by `8 * clockPeriod` (3,080 ticks), revalidate epoch/free membership,
then `addReg` exactly once. Rename requests during the window and any canRename block
are recorded; no stall occurred in this campaign.

**M004** — at a real branch-mispredict squash, register wrong-path X11 writers at
rename, require executed + not committed + ready, and skip exactly one matching
RenameHistory entry's front-map restore and paired Pwrong free. All other entries are
recorded and restored; the correct-path consumer's later source read of Pwrong is
traced.

## 5. Legacy isolation

* `configs/rnu_se.py` passes **no** `--chaos_*` flag and constructs no CHAOS SimObject.
* `iex_fault` hooks exist in the baseline but are inactive without their configuration.
* The RNU injector contains no RNG (`grep random|mt19937|random_device` returns only
  comments).
* Evidence: `isolation_evidence.txt`.

## 6. Determinism

Fixed ELF, argv, config, core/thread; event selection is the k-th eligible dynamic event
(`ceil(0.1N)`, `ceil(0.5N)`, `ceil(0.9N)`), never a cycle or random choice. One mutation
per fault run; every control/scan uses the same binary with injection disabled.

## 7. Known limitations

* Trace boundary is RNU → PRF read → execute → writeback → commit/squash. Issue-queue
  internal wakeup/select sub-events are not separately instrumented.
* M003 produced no genuine canRename stall; no stall is claimed.
* The historical workbook commit is unrecoverable; the baseline substitution is
  documented and explicitly authorized by the clean-start instruction.

## 8. Patch

The full diff against `52c29ca7` is `0001-rnu-clean-start.patch` in this directory.
It applies cleanly with `git apply --check` on a pristine checkout of that commit.
