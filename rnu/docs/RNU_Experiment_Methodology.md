# RNU experiment methodology (frozen)

## Fault models

* **M001 Source Register Mapping** — after both normal RAT lookups, exchange the two
  integer source physical tags of one target SUB. RAT, PRF, scoreboard and all other
  DynInsts are untouched. Eligibility: same int class, distinct tags, both ready,
  neither free, values differ.
* **M002 RAT Publish** — after the producer allocates Pnew and updates history, point
  the front RAT[X11] at X19's committed, ready Palt for exactly that Rename batch; the
  immediately following consumer must read X11 in the same batch and capture Palt;
  restore Pnew. History and committed map are never modified.
* **M003 Free List Release Delay** — at the normal commit release of an X11 Pold with
  zero front/committed/history references and not in the free list, defer `addReg` by
  8 × clockPeriod (3,080 ticks at 2.6 GHz), revalidate epoch/free membership, then
  `addReg` exactly once. Bounded delay, never a leak.
* **M004 Recovery Omission** — during a real branch-mispredict squash, skip exactly one
  X11 RenameHistory entry's front-map restore and paired Pwrong free. The writer must
  have executed, not committed, and be ready; all other entries restore normally.

## Contexts

C01 Baseline, C02 Activation Variation, C03 Limited Dependency (wrong result overwritten
before use), C04 Extended Dependency (multi-level integer chain), C05 Control &
Speculation (branch/mispredict path).

## Dynamic timing

For each Model×Context, a fault-off scan records the eligible-event sequence. Fault
ordinals are `ceil(0.1N)`, `ceil(0.5N)`, `ceil(0.9N)`. Faults are gated by the ordinal;
scans/controls use the identical ELF and binary with injection disabled.

## Trace and oracle

The trace is a strict 20-column CSV: EventID, ParentEventID, EventType, Tick, Pc, Seq,
Tid, Batch, Arch, Cls, Phys, Epoch, OwnerSeq, OwnerKind, Ready, Free, Inflight, Value,
Aux, Note. Every parent is an earlier event. Physical identity is class+index+epoch;
OwnerSeq is the real producing instruction. Terminal classification follows the
fault-bearing instruction to commit or squash, then compares the application signature
with the paired control. Masked cases require a directly recorded overwrite; squashed
cases require a squash event for the fault-bearing instruction/consumer.

## Oracle

The frozen Clean Start per-sample oracle is `../oracles/clean_start_analysis.tsv`.
It is compared field-by-field by `scripts/validate_results.py`.
