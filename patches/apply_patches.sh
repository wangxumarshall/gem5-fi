#!/usr/bin/env bash
#
# apply_patches.sh — reconstruct the BPU-final gem5 source tree from a clean
# upstream gem5 checkout at the recorded base commit.
#
# The BPU branch does not vendor the ~125 MB gem5 source tree. Instead it ships
# a single self-contained patch (BPU_gem5.patch) that layers the CHAOS framework
# plus the BPU fault injector (CHAOSBPUFI, M001-M005) on top of upstream gem5.
#
# The patch has root-relative paths (src/..., configs/...) and is byte-verified
# to reproduce the exact frozen tree (10269 files) from the base commit.
#
# Usage:
#   ./patches/apply_patches.sh                     # clone upstream to ./gem5
#   ./patches/apply_patches.sh /path/to/gem5       # apply into an existing tree
#
set -euo pipefail

PATCH_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PATCH="$PATCH_DIR/BPU_gem5.patch"
BASE="$(cat "$PATCH_DIR/gem5_base_commit.txt")"
UPSTREAM="https://github.com/gem5/gem5.git"
GEM5="${1:-$PATCH_DIR/../gem5}"

echo "BPU gem5 base commit : $BASE  (upstream v25.1.0.1-6-g62c7bf2848)"
echo "BPU gem5 patch       : $PATCH"
echo "gem5 worktree        : $GEM5"

if [ ! -d "$GEM5/.git" ]; then
    echo "Cloning upstream gem5 (shallow, base commit only) into $GEM5 ..."
    git clone --filter=blob:none --no-checkout "$UPSTREAM" "$GEM5"
    git -C "$GEM5" checkout "$BASE"
fi

cd "$GEM5"
HEAD="$(git rev-parse HEAD)"
if [ "$HEAD" != "$BASE" ]; then
    echo "WARNING: HEAD=$HEAD != base $BASE."
    echo "         Check out the base commit first for a byte-exact build:"
    echo "           git fetch $UPSTREAM $BASE && git checkout $BASE"
fi

git apply --check "$PATCH"
git apply "$PATCH"
echo "Applied BPU_gem5.patch successfully ($(git status --short | wc -l) changed paths)."

echo
echo "Next steps (native aarch64 host, openEuler):"
echo "  cd $GEM5 && scons -j16 build/ARM/gem5.opt      # clean build MUST be -j16"
echo "  # verify binary identity: sha256sum build/ARM/gem5.opt"
echo "  # expected: $(cat "$PATCH_DIR/gem5_opt_sha256.txt")"
