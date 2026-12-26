#!/usr/bin/env bash
# Runs every backend check at the same time: lint, format, types and tests.
# Shows the whole output of each one that fails, and exits 1 if any did.
set -euo pipefail
CDPATH="" cd "$(dirname "${BASH_SOURCE[0]}")/.."

CHECKS=("ruff check" "ruff format --check" "ty check" "pytest --quiet")
OUTPUT_FOLDER="$(mktemp -d)"

main() {
  local index process_ids=() failed_count=0

  trap clean_up EXIT
  trap 'exit 130' INT TERM

  for index in "${!CHECKS[@]}"; do
    # Unquoted on purpose: a check is a command and its options.
    uv run ${CHECKS[index]} >"$OUTPUT_FOLDER/$index" 2>&1 &
    process_ids+=("$!")
  done

  for index in "${!CHECKS[@]}"; do
    if wait "${process_ids[index]}"; then
      echo "passed: ${CHECKS[index]}"
    else
      failed_count=$((failed_count + 1))
      echo "FAILED: ${CHECKS[index]}"
      cat "$OUTPUT_FOLDER/$index"
    fi
  done

  if [[ "$failed_count" -gt 0 ]]; then
    echo "$failed_count of ${#CHECKS[@]} checks failed"
    exit 1
  fi
  echo "All ${#CHECKS[@]} checks passed"
}

# Also stops the checks still running after Ctrl+C, so no pytest keeps using the test database.
clean_up() {
  # With nothing left to stop, `kill` fails, and the rest must still run.
  kill $(jobs -pr) 2>/dev/null || true
  wait
  rm -r "$OUTPUT_FOLDER"
}

main
