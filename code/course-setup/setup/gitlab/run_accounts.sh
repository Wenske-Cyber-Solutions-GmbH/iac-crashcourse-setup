#!/usr/bin/env bash
# Creates the GitLab course accounts; run it yourself, the output shows one-time passwords.
set -euo pipefail
export AZURE_CONFIG_DIR="${AZURE_CONFIG_DIR:-$HOME/.azure}"
here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=run_lib.sh
source "$here/run_lib.sh"
require_gitlab_vm

usage="usage: bash run_accounts.sh <participants.csv> [00,01,...] [--reset] [--expires YYYY-MM-DD]"
csv=""
only=""
reset=0
expires=""
while [[ $# -gt 0 ]]; do
  arg="$1"
  shift
  if [[ "$arg" == "--reset" ]]; then reset=1
  elif [[ "$arg" == "--expires" ]]; then
    [[ $# -gt 0 && "$1" != --* ]] || { echo "$usage" >&2; exit 2; }
    expires="$1"
    shift
  elif is_numbers "$arg"; then only="$arg"
  elif [[ -z "$csv" ]]; then csv="$arg"
  else echo "unexpected argument: $arg" >&2; exit 2
  fi
done
[[ -n "$csv" && -r "$csv" ]] || { echo "$usage" >&2; exit 2; }

umask 077
out="$(mktemp -d)"
render_args=(accounts --participants-file "$csv" --out "$out/accounts.rb")
[[ -n "$only" ]] && render_args+=(--only "$only")
[[ "$reset" == 1 ]] && render_args+=(--reset)
[[ -n "$expires" ]] && render_args+=(--expires "$expires")
python3 "$here/render.py" "${render_args[@]}"
trap 'rm -rf "$out"' EXIT
rc=0
( run_rendered course-accounts "$out/accounts.rb" ) || rc=$?

if [[ "$rc" == 0 ]]; then
  echo "The run command is deleted. Note the one-time passwords now, hand them over separately from the user names, then clear this terminal's scrollback."
else
  echo "ERROR: the run failed or its run command could not be deleted (exit $rc); see the messages above. Note any one-time passwords shown above, then clear this terminal's scrollback." >&2
fi
exit "$rc"
