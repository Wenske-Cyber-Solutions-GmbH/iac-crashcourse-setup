#!/usr/bin/env bash
# Creates or updates the course groups and projects on the GitLab VM.
set -euo pipefail
export AZURE_CONFIG_DIR="${AZURE_CONFIG_DIR:-$HOME/.azure}"
here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=run_lib.sh
source "$here/run_lib.sh"
require_gitlab_vm

numbers="${1:-}"
is_numbers "$numbers" || { echo "usage: bash run_projects.sh 00,01,02 [--protect-main]" >&2; exit 2; }
shift
umask 077
out="$(mktemp -d)"
python3 "$here/render.py" projects --participants "$numbers" --out "$out/projects.rb" "$@"
trap 'rm -rf "$out"' EXIT
rc=0
( run_rendered course-projects "$out/projects.rb" ) || rc=$?
exit "$rc"
