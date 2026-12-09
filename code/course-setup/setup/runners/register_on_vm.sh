#!/bin/sh
# Registers one course runner; the token goes in via the environment, never as an argument.
set -eu
ETC=/etc/gitlab-runner
CONFIG="$ETC/config.toml"
# The component's default job image (opentofu-pipeline, input "image"); the jobs set their own.
IMAGE='alpine:3.22@sha256:49340b346798875b5592e5d420241f2f9cfba5f47e62ebb1446a1b34734e898f'
RULESET_DIR="$ETC/tflint-plugins"
RULESET_PLUGIN="$RULESET_DIR/github.com/terraform-linters/tflint-ruleset-azurerm/0.33.0/tflint-ruleset-azurerm"

token="${RUNNER_TOKEN:-}"
unset RUNNER_TOKEN

fail() {
  echo "ERROR: $1" >&2
  exit "${2:-1}"
}

# Exhaustive: only the two course keys; anything else stops before any change.
case "${RUNNER_KEY:-}" in
  course-plan) NAME=iac-course-plan; CERT=plan ;;
  course-apply) NAME=iac-course-apply; CERT=apply ;;
  *) fail "RUNNER_KEY must be course-plan or course-apply" 2 ;;
esac

guid() {
  printf '%s\n' "$1" | grep -Eqx '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'
}
guid "${CLIENT_ID:-}" || fail "CLIENT_ID is not a GUID" 2
guid "${TENANT_ID:-}" || fail "TENANT_ID is not a GUID" 2
printf '%s\n' "${GITLAB_URL:-}" | grep -Eqx 'https://[A-Za-z0-9.-]+' || fail "GITLAB_URL must be https://<host>" 2
case "$token" in
  glrt-*) ;;
  *) fail "RUNNER_TOKEN is not a runner authentication token (glrt-...)" ;;
esac
case "${token#glrt-}" in
  '' | *[!A-Za-z0-9_.-]*) fail "RUNNER_TOKEN contains unexpected characters" ;;
esac

[ -r "$ETC/azure/$CERT/client.pfx" ] || fail "certificate $ETC/azure/$CERT/client.pfx is missing"
if [ "$CERT" = plan ]; then
  [ -x "$RULESET_PLUGIN" ] || fail "tflint ruleset missing in $RULESET_DIR; run install_tflint_ruleset.sh first"
fi

# Exit 10 = name taken, 11 = free, anything else stops the run.
status=0
python3 - "$CONFIG" "$NAME" <<'PY' || status=$?
import sys
import tomllib

try:
    with open(sys.argv[1], "rb") as handle:
        runners = tomllib.load(handle).get("runners", [])
except Exception as error:
    print(f"ERROR: cannot read {sys.argv[1]}: {type(error).__name__}", file=sys.stderr)
    sys.exit(3)
sys.exit(10 if any(runner.get("name") == sys.argv[2] for runner in runners) else 11)
PY
case "$status" in
  11) ;;
  10) fail "$NAME is already registered on this host; check it, unregister it (gitlab-runner unregister --name $NAME) and run again" ;;
  *) fail "could not check $CONFIG for $NAME (status $status); nothing was registered" ;;
esac

# Make sure this gitlab-runner supports the flags we need.
help="$(gitlab-runner register --help 2>&1 || true)"
case "$help" in
  *CI_SERVER_TOKEN*) ;;
  *) fail "gitlab-runner register does not read CI_SERVER_TOKEN; not registering (the token would have to go on the command line)" ;;
esac
case "$help" in
  *--docker-pull-policy*) ;;
  *) fail "gitlab-runner register has no --docker-pull-policy; not registering" ;;
esac
case "$help" in
  *--docker-disable-cache*) ;;
  *) fail "gitlab-runner register has no --docker-disable-cache; not registering" ;;
esac

# No shared /cache volume: participants' jobs must not write into each other's runs.
set -- --non-interactive --url "$GITLAB_URL" --executor docker --docker-image "$IMAGE" \
  --description "$NAME" --docker-pull-policy if-not-present --docker-disable-cache \
  --env "ARM_CLIENT_ID=$CLIENT_ID" --env "ARM_TENANT_ID=$TENANT_ID" \
  --env "ARM_CLIENT_CERTIFICATE_PATH=/run/secrets/azure/client.pfx" \
  --docker-volumes "$ETC/azure/$CERT:/run/secrets/azure:ro"
if [ "$CERT" = plan ]; then
  # tflint finds the pre-installed ruleset there and makes no GitHub API call.
  set -- "$@" --env "TFLINT_PLUGIN_DIR=/opt/tflint-plugins" --docker-volumes "$RULESET_DIR:/opt/tflint-plugins:ro"
fi

rc=0
out="$(CI_SERVER_TOKEN="$token" gitlab-runner register "$@" 2>&1)" || rc=$?
token=""
printf '%s\n' "$out" | sed -E 's/glrt-[A-Za-z0-9_.-]*/glrt-<withheld>/g'
[ "$rc" = 0 ] || fail "gitlab-runner register failed (exit $rc)"
echo "registered $NAME"
