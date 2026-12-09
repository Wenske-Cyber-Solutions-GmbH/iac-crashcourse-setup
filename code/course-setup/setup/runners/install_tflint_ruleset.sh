#!/usr/bin/env bash
# Installs the tflint azurerm ruleset on the runner VM, before the plan runner is registered.
set -euo pipefail
export AZURE_CONFIG_DIR="${AZURE_CONFIG_DIR:-$HOME/.azure}"
here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=runner_lib.sh
source "$here/runner_lib.sh"
require_runner_vm
[[ $# -eq 0 ]] || { echo "usage: bash install_tflint_ruleset.sh" >&2; exit 2; }
rc=0
( run_on_runner_vm course-tflint-ruleset "$here/install_tflint_ruleset_on_vm.sh" ) || rc=$?
exit "$rc"
