#!/bin/sh
# Pre-installs the ruleset so jobs make no GitHub API calls; keep the version in line with .tflint.hcl.
set -eu
ETC=/etc/gitlab-runner
TARGET="$ETC/tflint-plugins"
TFLINT_VERSION=0.66.0
TFLINT_SHA256=22be11cadc25cd02401e94c0ccc91aa63467debb8485c2a755d98f4c0a9d1e2e
RULESET_VERSION=0.33.0
RULESET_SOURCE=github.com/terraform-linters/tflint-ruleset-azurerm
PLUGIN_PATH="$RULESET_SOURCE/$RULESET_VERSION/tflint-ruleset-azurerm"

fail() {
  echo "ERROR: $1" >&2
  exit 1
}

[ "$(uname -m)" = x86_64 ] || fail "this host is $(uname -m); the jobs use linux_amd64 binaries"

if [ -e "$TARGET" ]; then
  if [ -f "$TARGET/$PLUGIN_PATH" ] && [ -x "$TARGET/$PLUGIN_PATH" ]; then
    echo "already installed: $TARGET/$PLUGIN_PATH"
    sha256sum "$TARGET/$PLUGIN_PATH"
    exit 0
  fi
  fail "$TARGET exists but holds no ruleset $RULESET_VERSION; check it and remove it by hand"
fi

# Work next to the target (same file system), so the final step is one rename.
work="$(mktemp -d "$ETC/.tflint-install.XXXXXX")"
trap 'rm -rf "$work"' EXIT
curl -fsSL --proto '=https' --tlsv1.2 -o "$work/tflint.zip" \
  "https://github.com/terraform-linters/tflint/releases/download/v$TFLINT_VERSION/tflint_linux_amd64.zip" \
  || fail "tflint download failed"
echo "$TFLINT_SHA256  $work/tflint.zip" | sha256sum -c - || fail "tflint download does not match the pinned SHA-256"
python3 -c 'import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extract("tflint", sys.argv[2])' "$work/tflint.zip" "$work"
chmod 0755 "$work/tflint"
"$work/tflint" --version | grep -q "$TFLINT_VERSION" || fail "unexpected tflint version"

cat > "$work/ruleset.tflint.hcl" <<EOF
plugin "azurerm" {
  enabled = true
  version = "$RULESET_VERSION"
  source  = "$RULESET_SOURCE"
}
EOF
rc=0
out="$(cd "$work" && TFLINT_PLUGIN_DIR="$work/plugins" "$work/tflint" --init --config "$work/ruleset.tflint.hcl" 2>&1)" || rc=$?
printf '%s\n' "$out"
[ "$rc" = 0 ] || fail "tflint --init failed (exit $rc)"
case "$out" in
  *"signature is not verified"* | *"verification is disabled"*) fail "the ruleset signature was not verified; not installed" ;;
esac
[ -f "$work/plugins/$PLUGIN_PATH" ] && [ -x "$work/plugins/$PLUGIN_PATH" ] || fail "tflint did not install $PLUGIN_PATH"

chown -R root:root "$work/plugins"
chmod -R u=rwX,go=rX "$work/plugins"
mv "$work/plugins" "$TARGET"
echo "installed: $TARGET/$PLUGIN_PATH"
sha256sum "$TARGET/$PLUGIN_PATH"
