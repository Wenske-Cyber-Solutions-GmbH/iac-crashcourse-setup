#!/usr/bin/env bash
# Deletes the participants' guests and course accounts after a yes; never run it with --debug.
set -euo pipefail
export AZURE_CONFIG_DIR="${AZURE_CONFIG_DIR:-$HOME/.azure}"
# shellcheck source=../course_env.sh
source "$(dirname "$0")/../course_env.sh"

csv="${1:-}"
domain="${2:-}"
[[ -n "$csv" && -r "$csv" && -n "$domain" ]] || { echo "usage: bash remove_identities.sh <participants.csv> <domain>" >&2; exit 2; }
[[ "$domain" =~ ^[A-Za-z0-9.-]+\.[A-Za-z]{2,}$ ]] || { echo "invalid domain" >&2; exit 2; }
command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }
here="$(cd "$(dirname "$0")" && pwd)"
rows="$(python3 "$here/csv_rows.py" "$csv")"
base="https://graph.microsoft.com/v1.0/users"

# Prints id, created and address per exact match; fails on anything else.
lookup() {
  local filter="$1" json
  shift
  json="$(az rest --method GET --url "$base" --headers ConsistencyLevel=eventual \
    --url-parameters "\$filter=$filter" "\$count=true" "\$select=id,userPrincipalName,mail,mailNickname,userType,createdDateTime" \
    -o json)" || return 1
  printf '%s' "$json" | python3 "$here/exact_matches.py" "$@"
}

# Remembers each row as a delete target and as a line to show.
targets=()
shown=()
add_targets() {
  local label="$1" id created address
  while IFS=$'\t' read -r -u 4 id created address; do
    if [[ -n "$id" ]]; then
      targets+=("$id $label")
      shown+=("$label: $address (object $id, created $created)")
    fi
  done 4<<< "$2"
}

# 1. Look everything up; filter values are validated above.
while IFS=$'\t' read -r -u 3 nn email name; do
  if ! ids="$(lookup "userType eq 'Guest' and mail eq '$email'" guest "$email")"; then
    echo "ERROR: looking up the guest of participant $nn failed; stopped, nothing was deleted." >&2
    exit 1
  fi
  add_targets "guest of participant $nn" "$ids"
  if ! ids="$(lookup "userPrincipalName eq 'course-${nn}@${domain}' and mailNickname eq 'course-${nn}' and userType eq 'Member'" \
              account "course-${nn}@${domain}" "course-${nn}")"; then
    echo "ERROR: looking up the course account of participant $nn failed; stopped, nothing was deleted." >&2
    exit 1
  fi
  add_targets "course account $nn" "$ids"
done 3<<< "$rows"

if [[ ${#targets[@]} -eq 0 ]]; then
  echo "nothing to delete: none of the listed participants has a course guest or course account"
  exit 0
fi

# 2. Show the targets and ask; an old creation date may mean someone else's guest.
echo "These identities will be deleted from the tenant (domain $domain, list $csv):"
printf '  %s\n' "${shown[@]}"
echo "${#targets[@]} identities will be deleted. Type yes to delete them, anything else aborts:"
answer=""
read -r answer || true
[[ "$answer" == "yes" ]] || { echo "aborted, nothing was deleted"; exit 1; }

# 3. Delete.
failed=0
for target in "${targets[@]}"; do
  if az rest --method DELETE --url "$base/${target%% *}" -o none; then
    echo "removed ${target#* }"
  else
    echo "FAIL could not delete ${target#* }" >&2
    failed=1
  fi
done
if [[ "$failed" != 0 ]]; then
  echo "ERROR: at least one deletion failed (see above)." >&2
  exit 1
fi
