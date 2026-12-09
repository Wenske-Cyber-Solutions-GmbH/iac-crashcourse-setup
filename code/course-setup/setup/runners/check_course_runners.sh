#!/usr/bin/env bash
# Read-only check that config.toml on both runner VMs and GitLab agree on the plan and apply runners.
set -euo pipefail
export AZURE_CONFIG_DIR="${AZURE_CONFIG_DIR:-$HOME/.azure}"
here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=runner_lib.sh
source "$here/runner_lib.sh"
: "${RUNNER_VM_RG:?set RUNNER_VM_RG}" "${PLAN_VM_NAME:?set PLAN_VM_NAME}" "${APPLY_VM_NAME:?set APPLY_VM_NAME}"
require_gitlab_vm
[[ $# -eq 0 ]] || { echo "usage: bash check_course_runners.sh" >&2; exit 2; }

umask 077
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT

echo "=== 1. config.toml on the plan VM and the apply VM"
rc=0
( RC_VIEW_FILE="$out/plan.json"; RUNNER_VM_NAME="$PLAN_VM_NAME"
  run_on_runner_vm course-runner-readback-plan "$here/readback_on_vm.sh" ) || rc=$?
( RC_VIEW_FILE="$out/apply.json"; RUNNER_VM_NAME="$APPLY_VM_NAME"
  run_on_runner_vm course-runner-readback-apply "$here/readback_on_vm.sh" ) || rc=$?
if [[ "$rc" != 0 ]]; then
  echo "ERROR: the read-back on a runner VM failed (exit $rc)." >&2
  exit 1
fi
python3 "$here/check_runner_config.py" --plan "$out/plan.json" --apply "$out/apply.json" --ids "$out/ids" || exit 1
read -r plan_id apply_id < "$out/ids"

echo "=== 2. the same runners in GitLab"
python3 "$here/../gitlab/render.py" runners --plan-id "$plan_id" --apply-id "$apply_id" --out "$out/runners.rb"
( run_rendered course-runners-check "$out/runners.rb" ) || rc=$?
if [[ "$rc" != 0 ]]; then
  echo "ERROR: the GitLab side of the runners is not as expected (exit $rc)." >&2
  exit 1
fi
echo "ok   runners: config.toml and GitLab agree (plan runner $plan_id, apply runner $apply_id)"
