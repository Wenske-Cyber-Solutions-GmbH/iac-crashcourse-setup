#!/usr/bin/env bash
# Sets concurrent on both runner VMs: 4 parallel jobs on the plan VM, 2 on the apply VM.
set -euo pipefail
export AZURE_CONFIG_DIR="${AZURE_CONFIG_DIR:-$HOME/.azure}"
here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=runner_lib.sh
source "$here/runner_lib.sh"
: "${RUNNER_VM_RG:?set RUNNER_VM_RG}" "${PLAN_VM_NAME:?set PLAN_VM_NAME}" "${APPLY_VM_NAME:?set APPLY_VM_NAME}"
[[ $# -eq 0 ]] || { echo "usage: bash set_concurrent.sh" >&2; exit 2; }

( RUNNER_VM_NAME="$PLAN_VM_NAME"; RC_PARAMS=(CONCURRENT=4)
  run_on_runner_vm course-runner-concurrent-plan "$here/set_concurrent_on_vm.sh" )
( RUNNER_VM_NAME="$APPLY_VM_NAME"; RC_PARAMS=(CONCURRENT=2)
  run_on_runner_vm course-runner-concurrent-apply "$here/set_concurrent_on_vm.sh" )
echo "ok   concurrent set; check with: bash setup/runners/check_course_runners.sh"
