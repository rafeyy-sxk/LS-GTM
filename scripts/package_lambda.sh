#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DIST="$ROOT/lambda_dist"
rm -rf "$DIST"
mkdir -p "$DIST"
python3 -m pip install -r "$ROOT/requirements-lambda.txt" -t "$DIST"
cp -R "$ROOT/src/lsgtm" "$DIST/lsgtm"
echo "Lambda package written to $DIST"
