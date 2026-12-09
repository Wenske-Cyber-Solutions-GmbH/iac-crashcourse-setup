#!/bin/sh
# Registers one runner on this VM; RUNNER_TOKEN arrives as a protected run-command parameter.
set -eu
: "${RUNNER_NAME:?}" "${RUNNER_TOKEN:?}" "${GITLAB_URL:?}" "${AZURE_MODE:?}"
IMAGE='alpine:3.22@sha256:49340b346798875b5592e5d420241f2f9cfba5f47e62ebb1446a1b34734e898f'
RUNNER_DIR="${RUNNER_DIR:-/etc/gitlab-runner}"  # set only by the tests
CONFIG="$RUNNER_DIR/config.toml"

case "$RUNNER_NAME:$AZURE_MODE" in
  ci:none | plan:managed | plan:certificate | apply:managed | apply:certificate) ;;
  *) echo "RUNNER_NAME $RUNNER_NAME with AZURE_MODE $AZURE_MODE is not a valid runner" >&2; exit 2 ;;
esac
# A new runner VM installs Docker and gitlab-runner on first boot; wait for that to finish.
if command -v cloud-init >/dev/null 2>&1; then
  cloud-init status --wait >/dev/null 2>&1 || echo "cloud-init reported an error; checking gitlab-runner anyway" >&2
fi
if ! command -v gitlab-runner >/dev/null 2>&1; then
  echo "gitlab-runner is not installed on this VM. Check the first-boot log: /var/log/cloud-init-output.log" >&2
  exit 1
fi
if [ -f "$CONFIG" ] && grep -Eq "^[[:space:]]*name = \"$RUNNER_NAME\"\$" "$CONFIG"; then
  echo "runner $RUNNER_NAME is already registered on this VM. Remove it first: gitlab-runner unregister --name $RUNNER_NAME" >&2
  exit 1
fi

set -- --non-interactive --url "$GITLAB_URL" --executor docker --docker-image "$IMAGE" --description "$RUNNER_NAME"
case "$AZURE_MODE" in
  none) ;;
  managed)
    : "${CLIENT_ID:?}" "${TENANT_ID:?}"
    set -- "$@" --env ARM_USE_MSI=true --env "ARM_CLIENT_ID=$CLIENT_ID" --env "ARM_TENANT_ID=$TENANT_ID"
    ;;
  certificate)
    : "${CLIENT_ID:?}" "${TENANT_ID:?}"
    if [ ! -f "$RUNNER_DIR/azure/$RUNNER_NAME/client.pfx" ]; then
      echo "$RUNNER_DIR/azure/$RUNNER_NAME/client.pfx is missing. Create the certificate first." >&2
      exit 1
    fi
    set -- "$@" --env "ARM_CLIENT_ID=$CLIENT_ID" --env "ARM_TENANT_ID=$TENANT_ID" \
      --env ARM_CLIENT_CERTIFICATE_PATH=/run/secrets/azure/client.pfx \
      --docker-volumes "$RUNNER_DIR/azure/$RUNNER_NAME:/run/secrets/azure:ro"
    ;;
esac

# gitlab-runner register reads the token from CI_SERVER_TOKEN, so it never appears in a command line.
CI_SERVER_TOKEN="$RUNNER_TOKEN"
export CI_SERVER_TOKEN
unset RUNNER_TOKEN
gitlab-runner register "$@"
unset CI_SERVER_TOKEN
echo "runner entries on this VM (name, id, volumes):"
grep -E '^[[:space:]]*(name|id|volumes) =' "$CONFIG"
