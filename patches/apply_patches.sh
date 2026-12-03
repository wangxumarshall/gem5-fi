#!/bin/bash
# Apply the CACHE-FI patch set to a gem5 checkout at the recorded commit.
set -e
GEM5=${1:?usage: apply_patches.sh /path/to/gem5}
HERE=$(cd "$(dirname "$0")" && pwd)
COMMIT=$(cat "$HERE/gem5_commit.txt")
CUR=$(git -C "$GEM5" rev-parse HEAD)
if [ "$CUR" != "$COMMIT" ]; then
  echo "gem5 HEAD $CUR != required $COMMIT" >&2
  exit 1
fi
git -C "$GEM5" apply "$HERE/gem5_tracked_changes.patch"
cp "$HERE/cache_fi.cc" "$HERE/cache_fi.hh" "$GEM5/src/mem/cache/"
echo "patches applied to $GEM5 (commit $COMMIT)"
