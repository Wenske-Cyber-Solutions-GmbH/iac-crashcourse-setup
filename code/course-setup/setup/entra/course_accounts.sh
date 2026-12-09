#!/usr/bin/env bash
# Creates course-<nn> accounts with one-time passwords; run it yourself, never with --debug.
set -euo pipefail
export AZURE_CONFIG_DIR="${AZURE_CONFIG_DIR:-$HOME/.azure}"
# shellcheck source=../course_env.sh
source "$(dirname "$0")/../course_env.sh"

csv="${1:-}"
domain="${2:-}"
[[ -n "$csv" && -r "$csv" && -n "$domain" ]] || { echo "usage: bash course_accounts.sh <participants.csv> <domain>" >&2; exit 2; }
[[ "$domain" =~ ^[A-Za-z0-9.-]+\.[A-Za-z]{2,}$ ]] || { echo "invalid domain" >&2; exit 2; }
command -v openssl >/dev/null && command -v python3 >/dev/null || { echo "openssl and python3 are required" >&2; exit 1; }
here="$(cd "$(dirname "$0")" && pwd)"
rows="$(python3 "$here/csv_rows.py" "$csv")"

new_password() {
  local candidate
  while true; do
    candidate="$(openssl rand -base64 30 | tr -dc 'A-Za-z0-9' | cut -c1-20)"
    [[ ${#candidate} -eq 20 && "$candidate" =~ [a-z] && "$candidate" =~ [A-Z] && "$candidate" =~ [0-9] ]] && { printf '%s' "$candidate"; return; }
  done
}

ids=()
passwords=()
failed=0
pending=""

print_blocks() {
  echo "--- object IDs (for participant_object_ids)"
  if [[ ${#ids[@]} -gt 0 ]]; then
    printf '%s\n' "${ids[@]}"
  fi
  echo "--- one-time passwords (hand them over separately from the user names; none of them is stored)"
  if [[ ${#passwords[@]} -gt 0 ]]; then
    printf '%s\n' "${passwords[@]}"
  fi
}

# Interrupted: show the accounts created so far, so that no password is lost.
interrupted() {
  # Ignore further signals so the printing completes.
  trap '' INT TERM
  echo "ERROR: interrupted; the accounts created so far are listed below." >&2
  if [[ -n "$pending" ]]; then
    echo "ERROR: the request for participant $pending was interrupted; check whether course-$pending@$domain exists and, if so, reset its password." >&2
  fi
  print_blocks
  exit "$1"
}
trap 'interrupted 130' INT
trap 'interrupted 143' TERM

while IFS=$'\t' read -r -u 3 nn email name; do
  upn="course-${nn}@${domain}"
  one_time="$(new_password)"
  pending="$nn"
  if id="$(printf '%s' "$one_time" | python3 -c 'import json,sys; nn,name,upn=sys.argv[1:4]; print(json.dumps({"accountEnabled": True, "displayName": name, "mailNickname": "course-"+nn, "userPrincipalName": upn, "usageLocation": "DE", "passwordProfile": {"forceChangePasswordNextSignIn": True, "password": sys.stdin.read()}}))' "$nn" "$name" "$upn" \
       | az rest --method POST --url "https://graph.microsoft.com/v1.0/users" \
           --headers "Content-Type=application/json" --body @- --query id -o tsv)"; then
    ids+=("$nn $id")
    passwords+=("$nn $upn  one-time password: $one_time")
  else
    status=$?
    # Killed by a signal, even if bash lost the trap: stop.
    if [[ "$status" -gt 128 ]]; then
      interrupted "$status"
    fi
    echo "FAILED participant $nn" >&2
    failed=1
  fi
  pending=""
done 3<<< "$rows"

print_blocks
if [[ "$failed" != 0 ]]; then
  echo "ERROR: at least one participant FAILED (see above)." >&2
  exit 1
fi
