#!/usr/bin/env bash
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$HERE/elf"
for s in "$HERE"/src/*.S; do
  b=$(basename "$s" .S)
  aarch64-openEuler-linux-gcc -nostdlib -static -o "$HERE/elf/$b" "$s"
  echo "built $b"
done
