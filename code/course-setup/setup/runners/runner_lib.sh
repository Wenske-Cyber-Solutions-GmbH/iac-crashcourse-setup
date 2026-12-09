#!/usr/bin/env bash
# Runs scripts on the runner VM; the one secret goes through stdin, never on a command line.

RUNNER_LIB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../gitlab/run_lib.sh
source "$RUNNER_LIB_DIR/../gitlab/run_lib.sh"

RC_PARAMS=()
RC_SECRET_NAME=""
RC_SECRET=""

require_runner_vm() {
  : "${RUNNER_VM_RG:?set RUNNER_VM_RG}" "${RUNNER_VM_NAME:?set RUNNER_VM_NAME}"
}

# run_on_runner_vm <run-command-name> <script>...; call it in a subshell.
run_on_runner_vm() {
  local name="$1" part create_status
  shift
  require_runner_vm || return 1
  if [[ -n "$RC_SECRET_NAME" && -z "$RC_SECRET" ]]; then
    echo "ERROR: the secret $RC_SECRET_NAME is empty; nothing was run." >&2
    return 1
  fi
  [[ $# -gt 0 ]] || { echo "ERROR: no script given" >&2; return 1; }
  rc_begin "$RUNNER_VM_RG" "$RUNNER_VM_NAME" "$name" || return 1
  for part in "$@"; do
    cat "$part" >> "$RC_WORK/script.sh" || { echo "ERROR: could not read $part" >&2; return 1; }
  done
  local args=(--script @"$RC_WORK/script.sh" --async-execution false --timeout-in-seconds 600 -o none)
  if [[ ${#RC_PARAMS[@]} -gt 0 ]]; then
    args+=(--parameters "${RC_PARAMS[@]}")
  fi
  RC_CREATED=1
  create_status=0
  if [[ -n "$RC_SECRET_NAME" ]]; then
    printf '%s' "$RC_SECRET" | rc_az create "${args[@]}" --protected-parameters "$RC_SECRET_NAME=@-" \
      || create_status=$?
  else
    rc_az create "${args[@]}" < /dev/null || create_status=$?
  fi
  rc_finish "$create_status"
}
