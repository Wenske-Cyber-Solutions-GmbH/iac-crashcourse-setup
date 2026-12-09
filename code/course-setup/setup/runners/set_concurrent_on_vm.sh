#!/bin/sh
# Sets concurrent in config.toml; gitlab-runner reloads the file by itself.
set -eu
umask 077
CONFIG=/etc/gitlab-runner/config.toml
case "${CONCURRENT:-}" in
  [1-9] | 1[0-6]) ;;
  *) echo "ERROR: CONCURRENT must be 1 to 16" >&2; exit 2 ;;
esac
grep -Eq '^concurrent = [0-9]+$' "$CONFIG" || { echo "ERROR: no concurrent line in $CONFIG" >&2; exit 1; }
# Rewrite in place so owner and mode stay as they are.
sed -E "s/^concurrent = [0-9]+\$/concurrent = $CONCURRENT/" "$CONFIG" > "$CONFIG.new"
cat "$CONFIG.new" > "$CONFIG"
rm -f "$CONFIG.new"
grep -E '^concurrent = ' "$CONFIG"
