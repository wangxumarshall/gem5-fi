#!/usr/bin/env bash
# usage: run_one.sh MODEL CTX MODE ORDINAL RUNID TIMING
set -uo pipefail
ROOT=/home/sdc/gem5-fi-Dispatch/v2
GEM5_BIN=${GEM5_BIN:-$ROOT/working/gem5/build/ARM/gem5.opt}
CONFIG=$ROOT/configs/disp_se.py
RUNS=${RUNS:-$ROOT/runs}
TIMEOUT_S=${DISP_TIMEOUT:-300}
model=$1; ctx=$2; mode=$3; ordinal=${4:-0}; runid=$5; timing=${6:-NA}
case "$model" in M001|M002|M003) ;; *) echo "bad model $model" >&2; exit 2;; esac
elf=$ROOT/workloads/build/${model}_${ctx}
[ -x "$elf" ] || { echo "missing $elf" >&2; exit 2; }
pc=0x$(nm "$elf" | awk '$3=="target_op"{print $1; exit}')
iqs=1; [ "$model" = M001 ] && iqs=2
out=$RUNS/samples/$runid; trace=$RUNS/traces/$runid.csv
rm -rf "$out"; mkdir -p "$out" "$RUNS/traces"
role=prescan; [ "$mode" = fault ] && role=fault; [ "$mode" = control ] && role=control
export DISP_MODEL=$model DISP_ROLE=$role DISP_ORDINAL=$ordinal DISP_RUNID=$runid
export DISP_CTX=$ctx DISP_TIMING=$timing DISP_TRACE=$trace DISP_FAULTID="DISP-${model}-${ctx}-${timing}"
export DISP_PC1=$pc DISP_DISASM=$ROOT/workloads/disasm/${model}_${ctx}.txt
start=$(date +%s)
timeout "$TIMEOUT_S" "$GEM5_BIN" --outdir="$out" "$CONFIG" \
    --cmd="$elf" --iqs="$iqs" --iq_entries=32 --lq_entries=32 --sq_entries=32 \
    --max_ticks=500000000 >"$out/stdout.txt" 2>"$out/stderr.txt"
rc=$?; end=$(date +%s)
printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$runid" "$model" "$ctx" "$mode" \
  "$ordinal" "$rc" "$((end-start))" "$trace" >> "$RUNS/index.tsv"
echo "$runid rc=$rc elapsed=$((end-start))s"
exit 0
