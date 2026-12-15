#!/usr/bin/env bash
set -euo pipefail
BASE="${1:-$(pwd)}"
PATCH="$(cd "$(dirname "$0")" && pwd)/ISU_gem5.patch"
cd "$BASE"
git apply --check "$PATCH"
git apply "$PATCH"
echo "Applied ISU_gem5.patch to $BASE"
