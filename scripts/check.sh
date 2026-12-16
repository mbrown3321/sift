#!/usr/bin/env bash
# Run sift's checks: lint, format, typecheck, test (default: all, in that order).
#   scripts/check.sh            all four
#   scripts/check.sh lint test  just those
set -uo pipefail
cd "$(dirname "$0")/.."

run() {
  case $1 in
    lint) uv run --quiet ruff check . ;;
    format) uv run --quiet ruff format --check . ;;
    typecheck) uv run --quiet mypy ;;
    test) uv run --quiet pytest -q ;;
    *) echo "unknown check: $1 (use lint, format, typecheck, test)" >&2; return 2 ;;
  esac
}

checks=("$@")
[ ${#checks[@]} -eq 0 ] && checks=(lint format typecheck test)
for check in "${checks[@]}"; do
  if ! output=$(run "$check" 2>&1); then
    echo "Check failed: $check"
    echo
    tail -n 40 <<<"$output"
    exit 1
  fi
  echo "ok: $check"
done
