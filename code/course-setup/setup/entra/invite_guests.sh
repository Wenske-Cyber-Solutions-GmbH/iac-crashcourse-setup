#!/usr/bin/env bash
# Invites the participants as guests and prints their object IDs; never run it with --debug.
set -euo pipefail
export AZURE_CONFIG_DIR="${AZURE_CONFIG_DIR:-$HOME/.azure}"
# shellcheck source=../course_env.sh
source "$(dirname "$0")/../course_env.sh"

csv="${1:-}"
[[ -n "$csv" && -r "$csv" ]] || { echo "usage: bash invite_guests.sh <participants.csv>" >&2; exit 2; }
command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }
here="$(cd "$(dirname "$0")" && pwd)"
rows="$(python3 "$here/csv_rows.py" "$csv")"

failed=0
while IFS=$'\t' read -r -u 3 nn email name; do
  body="$(python3 -c 'import json,sys; print(json.dumps({"invitedUserEmailAddress": sys.argv[1], "invitedUserDisplayName": sys.argv[2], "inviteRedirectUrl": "https://myapplications.microsoft.com", "sendInvitationMessage": True}))' "$email" "$name")"
  if id="$(az rest --method POST --url "https://graph.microsoft.com/v1.0/invitations" \
       --headers "Content-Type=application/json" --body "$body" --query "invitedUser.id" -o tsv)"; then
    echo "$nn $id"
  else
    echo "FAILED participant $nn" >&2
    failed=1
  fi
done 3<<< "$rows"
if [[ "$failed" != 0 ]]; then
  echo "ERROR: at least one participant FAILED (see above)." >&2
  exit 1
fi
