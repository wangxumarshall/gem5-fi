#!/usr/bin/env bash
# usage: run_one.sh MODEL CONTEXT MODE ORDINAL RUNID
set -uo pipefail
source "$(dirname "$0")/_env.sh"
model=$1; ctx=$2; mode=$3; ordinal=${4:-0}; runid=$5
case "$model" in
  M001) wl=rnu_src_swap ;;
  M002) wl=rnu_rat_publish ;;
  M003) wl=rnu_release_delay ;;
  M004) wl=rnu_spec_rollback ;;
  *) echo "bad model" >&2; exit 2 ;;
esac
elf=$ELF_DIR/${wl}_${ctx}
[ -x "$elf" ] || { echo "missing $elf" >&2; exit 2; }
sym() { nm "$elf" | awk -v s="$1" '$3==s {print $1; exit}'; }
case "$model" in
  M001) pc=0x$(sym target_sub) ;;
  M002) pc=0x$(sym m2_producer); pc2=0x$(sym m2_consumer); pc3=0x$(sym _start) ;;
  M004) pc=0x$(sym m4_reset); pc2=0x$(sym m4_wrong_writer); pc3=0x$(sym m4_correct_consumer); pc4=0x$(sym m4_branch) ;;
esac
[ -n "${RNU_PC_OVERRIDE:-}" ] && pc=$RNU_PC_OVERRIDE
[ -n "${RNU_PC3_OVERRIDE:-}" ] && pc3=$RNU_PC3_OVERRIDE
out=$RUNS/samples/$runid; trace=$RUNS/traces/$runid.csv
rm -rf "$out"; mkdir -p "$out" "$RUNS/traces"
role=prescan; [ "$mode" = fault ] && role=fault; [ "$mode" = control ] && role=control
export RNU_MODEL=$model RNU_ROLE=$role RNU_ORDINAL=$ordinal RNU_RUNID=$runid
export RNU_CTX=$ctx RNU_TIMING=${RNU_TIMING:-NA} RNU_TRACE=$trace
export RNU_PC=${pc:-0} RNU_PC2=${pc2:-0} RNU_PC3=${pc3:-0} RNU_PC4=${pc4:-0} RNU_ARCH=11
start=$(date +%s)
timeout "$TIMEOUT_S" "$GEM5_BIN" --outdir="$out" "$CONFIG" \
    --cmd="$elf" --maxinsts=2000000 --max_ticks=50000000 \
    >"$out/stdout.txt" 2>"$out/stderr.txt"
rc=$?; end=$(date +%s)
printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$runid" "$model" "$ctx" "$mode" \
  "$ordinal" "$rc" "$((end-start))" "$trace" >> "$RUNS/index.tsv"
echo "$runid rc=$rc"
exit 0
