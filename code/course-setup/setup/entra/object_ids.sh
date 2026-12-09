#!/usr/bin/env bash
# Read-only: prints the object ID of each participant's existing guest or course account.
set -euo pipefail
export AZURE_CONFIG_DIR="${AZURE_CONFIG_DIR:-$HOME/.azure}"
# shellcheck source=../course_env.sh
source "$(dirname "$0")/../course_env.sh"

csv="${1:-}"
domain="${2:-}"
[[ -n "$csv" && -r "$csv" && -n "$domain" ]] || { echo "usage: bash object_ids.sh <participants.csv> <domain>" >&2; exit 2; }
[[ "$domain" =~ ^[A-Za-z0-9.-]+\.[A-Za-z]{2,}$ ]] || { echo "invalid domain" >&2; exit 2; }
command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }
here="$(cd "$(dirname "$0")" && pwd)"
rows="$(python3 "$here/csv_rows.py" "$csv")"
base="https://graph.microsoft.com/v1.0/users"

# Prints one id per exact match; fails on anything else.
lookup() {
  local filter="$1" json
  shift
  json="$(az rest --method GET --url "$base" --headers ConsistencyLevel=eventual \
    --url-parameters "\$filter=$filter" "\$count=true" "\$select=id,userPrincipalName,mail,mailNickname,userType,createdDateTime" \
    -o json)" || return 1
  printf '%s' "$json" | python3 "$here/exact_matches.py" "$@" | cut -f1
}

missing=()
failed=0
while IFS=$'\t' read -r -u 3 nn email name; do
  if ! guest="$(lookup "userType eq 'Guest' and mail eq '$email'" guest "$email")" ||
     ! account="$(lookup "userPrincipalName eq 'course-${nn}@${domain}' and mailNickname eq 'course-${nn}' and userType eq 'Member'" \
                  account "course-${nn}@${domain}" "course-${nn}")"; then
    echo "FAIL participant $nn: lookup failed" >&2
    failed=1
    continue
  fi
  found="$(printf '%s\n%s\n' "$guest" "$account" | sed '/^$/d')"
  if [[ -z "$found" ]]; then
    missing+=("$nn")
  elif [[ "$found" == *$'\n'* ]]; then
    echo "FAIL participant $nn: more than one guest or course account" >&2
    failed=1
  else
    echo "$nn $found"
  fi
done 3<<< "$rows"

if [[ ${#missing[@]} -gt 0 ]]; then
  echo "missing: ${missing[*]} (invite or create only these, with a csv of just their rows)" >&2
fi
if [[ "$failed" != 0 || ${#missing[@]} -gt 0 ]]; then
  exit 1
fi
