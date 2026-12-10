#!/usr/bin/env bash
# generate_disassembly.sh — regenerate objdump disassembly + nm symbol maps for
# the 5 final round-4 C05 ELFs.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ELF="$HERE/../builds/elf"
DIS="$HERE/../builds/disasm"
SYM="$HERE/../builds/symbol_maps"

mkdir -p "$DIS" "$SYM"
for f in bpu_btb_hit bpu_direction bpu_indirect bpu_ras_push bpu_local_update; do
    objdump -d "$ELF/$f" > "$DIS/$f.dis"
    nm "$ELF/$f" > "$SYM/$f.nm"
done

echo "Disassembly -> $DIS ; symbol maps -> $SYM"