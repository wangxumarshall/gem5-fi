# Dispatch formal evidence index (v2)

Authoritative package: `Dispatch_Final_Propagation_Evidence_0101_v2.zip`
- size: 13,643,832 bytes
- SHA256: 7f3ffa67df84dc2b7927d3d2e8cf1ab136f66ea8969ffe122fb02811e5026df2
- kept outside git as a frozen archive; the full inner file hash list is
  `dispatch/evidence/v2_SHA256SUMS.txt`.

## Contents
- 15 golden prescans, 15 matched controls, 45 formal faults, 3 C05 SUPPLEMENTARY
  faults + 3 SUPPLEMENTARY controls (85 raw traces total, including 4 non-formal
  smoke/sanity traces clearly named V2-SMOKE-* / SANITY-*).
- Per run: `runs/traces/<SampleRunID>.csv` and `runs/samples/<SampleRunID>/`
  (stdout, stderr, config.ini, config.json, stats.txt).
- Structured: run_manifest.csv, timing_eligible_events.csv, timing_v1_v2_comparison.csv,
  eligibility_audit.csv, event_ledger.csv, causal_graph.json,
  physical_register_versions.csv, producer_consumer_edges.csv,
  dispatch_block_skid_retry.csv, execution_value_trace.csv,
  branch_prediction_resolution.csv, squash_cleanup.csv, c03_overwrite_evidence.csv,
  fault_control_timing_comparison.csv, integrity_check.csv,
  terminal_classification.csv, supplementary_manifest.csv.

## Formal outcomes (frozen)
- Integrity gates: 45/45 PASS.
- Terminal states: ROUTE_ONLY 11, ADMISSION_DELAY_ONLY 23, SQUASHED 11.
- Application results match the native AArch64 oracle for 45/45 faults and 15/15 controls.
- C05 supplementary: all three models capture a faulted target that is later squashed.

## Verification
1. `sha256sum Dispatch_Final_Propagation_Evidence_0101_v2.zip` must equal the value above.
2. Extract and run `sha256sum -c SHA256SUMS.txt` inside `evidence/`.
3. For any SampleRunID, open `runs/traces/<SampleRunID>.csv`; EventID/ParentEventID and
   EdgeKind reconstruct processing, data, resource/block and control edges.
