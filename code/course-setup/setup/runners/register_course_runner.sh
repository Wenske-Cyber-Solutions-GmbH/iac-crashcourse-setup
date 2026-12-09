#!/usr/bin/env bash
# Registers one course runner on the runner VM; run it yourself, it asks for the runner token.
set -euo pipefail
export AZURE_CONFIG_DIR="${AZURE_CONFIG_DIR:-$HOME/.azure}"
here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=runner_lib.sh
source "$here/runner_lib.sh"
require_runner_vm

usage="usage: bash register_course_runner.sh course-plan|course-apply <client-id>"
guid_re='^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
key="${1:-}"
client="${2:-}"
case "$key" in
  course-plan | course-apply) ;;
  *) echo "$usage" >&2; exit 2 ;;
esac
[[ $# -eq 2 && "$client" =~ $guid_re ]] || { echo "$usage (client ID as a lowercase GUID)" >&2; exit 2; }
[[ "${AZ_TENANT_ID:-}" =~ $guid_re ]] || { echo "set AZ_TENANT_ID to the tenant ID (lowercase GUID)" >&2; exit 2; }
[[ "${GITLAB_URL:-}" =~ ^https://[A-Za-z0-9.-]+$ ]] || { echo "set GITLAB_URL to https://<gitlab-host>" >&2; exit 2; }

token=""
if [[ -t 0 ]]; then
  printf 'Paste the runner authentication token of iac-%s (input hidden): ' "$key" >&2
  IFS= read -rs token || true
  echo >&2
else
  IFS= read -r token || true
fi
if [[ ! "$token" =~ ^glrt-[A-Za-z0-9_.-]+$ ]]; then
  token=""
  echo "ERROR: that is not a runner authentication token (glrt-...); nothing was run." >&2
  exit 1
fi

RC_PARAMS=("RUNNER_KEY=$key" "CLIENT_ID=$client" "TENANT_ID=$AZ_TENANT_ID" "GITLAB_URL=$GITLAB_URL")
RC_SECRET_NAME=RUNNER_TOKEN
RC_SECRET="$token"
token=""
rc=0
( run_on_runner_vm "register-iac-$key" "$here/register_on_vm.sh" "$here/readback_on_vm.sh" ) || rc=$?
RC_SECRET=""
if [[ "$rc" == 0 ]]; then
  echo "Registered iac-$key. Next: bash $here/check_course_runners.sh (both runners), then unpause them in GitLab."
else
  echo "ERROR: registration failed or its run command could not be deleted (exit $rc); see above. If the runner was registered with the wrong token, unregister it on the VM and reset its token in GitLab." >&2
fi
exit "$rc"
