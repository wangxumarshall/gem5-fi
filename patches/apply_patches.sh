#!/usr/bin/env bash
#
# Apply the IFU gem5 patch onto a clean gem5 checkout at the recorded base
# commit.  By default the external gem5 tree is expected at ../gem5 relative
# to the repository root; pass another path as the first argument.
#
#   ./patches/apply_patches.sh [path-to-gem5]
#
set -euo pipefail

PATCH_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$PATCH_DIR/.." && pwd)"
PATCH="$PATCH_DIR/IFU_gem5.patch"
BASE="$(cat "$PATCH_DIR/gem5_base_commit.txt")"
GEM5="${1:-$REPO_ROOT/../gem5}"

echo "IFU gem5 base commit : $BASE"
echo "IFU gem5 patch       : $PATCH"
echo "gem5 worktree        : $GEM5"

test -d "$GEM5/.git" || { echo "ERROR: $GEM5 is not a gem5 git worktree" >&2; exit 2; }

cd "$GEM5"
HEAD="$(git rev-parse HEAD)"
if [ "$HEAD" != "$BASE" ]; then
    echo "WARNING: HEAD=$HEAD != base $BASE."
    echo "         Check out the base commit first for a byte-exact build:"
    echo "         git checkout $BASE"
fi

git apply --check "$PATCH"
git apply "$PATCH"
echo "Applied IFU_gem5.patch successfully."
