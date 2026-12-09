#!/usr/bin/env bash
# Removes the GitLab course accounts; run again later to confirm they are gone.
set -euo pipefail
export AZURE_CONFIG_DIR="${AZURE_CONFIG_DIR:-$HOME/.azure}"
here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=run_lib.sh
source "$here/run_lib.sh"
require_gitlab_vm

csv=""
only=""
for arg in "$@"; do
  if is_numbers "$arg"; then only="$arg"
  elif [[ -z "$csv" ]]; then csv="$arg"
  else echo "unexpected argument: $arg" >&2; exit 2
  fi
done
[[ -n "$csv" && -r "$csv" ]] || { echo "usage: bash run_remove_accounts.sh <participants.csv> [00,01,...]" >&2; exit 2; }

umask 077
out="$(mktemp -d)"
render_args=(remove-accounts --participants-file "$csv" --out "$out/remove.rb")
[[ -n "$only" ]] && render_args+=(--only "$only")
python3 "$here/render.py" "${render_args[@]}"
trap 'rm -rf "$out"' EXIT
rc=0
( run_rendered course-remove-accounts "$out/remove.rb" ) || rc=$?
exit "$rc"
