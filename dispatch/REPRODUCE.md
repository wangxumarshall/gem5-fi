# Clean-environment reproduction

## Requirements
- AArch64 Linux host (the official runs used openEuler on localhost0101).
- gcc/g++ 12+, python3 11+, scons 4.5+.
- aarch64-openEuler-linux-gcc (or set CC/CXX appropriately) for the static workloads.
- ~10 GB free disk for a gem5 build.

## 1. Get the source
```
git clone https://github.com/wangxumarshall/gem5-fi.git
cd gem5-fi
git checkout Dispatch
```

## 2. Build gem5
```
scons build/ARM/gem5.opt -j16
sha256sum build/ARM/gem5.opt
```
The official binary SHA256 is recorded in dispatch/README.md. A rebuild from this
branch should reproduce the same source behavior; binary hashes can differ if the
toolchain differs.

## 3. Build workloads and oracle
```
bash dispatch/workloads/build.sh
# On an AArch64 host, run each ELF natively for the oracle:
for f in dispatch/workloads/build/*; do ./$f; done
# Compare with dispatch/workloads/oracle/native_oracle.tsv
```

## 4. Run a single sample
```
DISP_TIMEOUT=300 dispatch/scripts/run_one.sh M001 C01 fault 10 RUN-M001-C01-T02 T02
```
Modes: prescan | control | fault. Ordinal is the position in the eligible-event stream.

## 5. Golden prescan and formal matrix
```
python3 dispatch/scripts/run_campaign.py prescan   # 15 prescans, computes N and T01/02/03
python3 dispatch/scripts/run_campaign.py all       # 15 controls + 45 faults
python3 dispatch/scripts/analyze_v2.py             # structured evidence
python3 dispatch/scripts/run_supp_c05.py           # 3 C05 supplementary + controls
```
Outputs go to `runs/traces/<SampleRunID>.csv`, `runs/samples/<SampleRunID>/`, and
the structured CSVs under `runs/`.

## 6. Verify the frozen official evidence
```
unzip -q Dispatch_Final_Propagation_Evidence_0101_v2.zip -d v2_evidence
cd v2_evidence/evidence && sha256sum -c SHA256SUMS.txt
```
Then map any `SampleRunID` to `runs/traces/<SampleRunID>.csv` and the structured tables.
The zip SHA256 is in `dispatch/evidence/v2_EVIDENCE_ZIP.sha256`.

## Determinism
No PRNG is used. Timing is a deterministic ordinal over eligible Dispatch decision
events, never wall-clock or cycles. Fault and Control share ELF, input, config,
topology, ROI and warm-up.
