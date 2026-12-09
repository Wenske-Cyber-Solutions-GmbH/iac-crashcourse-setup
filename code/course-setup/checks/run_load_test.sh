#!/usr/bin/env bash
# Runs one mode of the Lab 6 load test on the GitLab VM (open, report or cleanup).
set -euo pipefail
export AZURE_CONFIG_DIR="${AZURE_CONFIG_DIR:-$HOME/.azure}"
here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=../setup/gitlab/run_lib.sh
source "$here/../setup/gitlab/run_lib.sh"
require_gitlab_vm

mode="${1:-}"
case "$mode" in
  open | report | cleanup) ;;
  *) echo "usage: bash run_load_test.sh open|report|cleanup [--count N | --participants 01,02]" >&2; exit 2 ;;
esac
shift
umask 077
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT
python3 "$here/render_load_test.py" --mode "$mode" --out "$out/load.rb" "$@" || exit 2
rc=0
( run_rendered "course-load-$mode" "$out/load.rb" ) || rc=$?
exit "$rc"
