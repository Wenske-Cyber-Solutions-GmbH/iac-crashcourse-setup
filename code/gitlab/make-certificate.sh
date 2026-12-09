#!/bin/sh
# Creates client.pfx for one runner once (runbook section 7) and prints only its public certificate.
set -eu
: "${RUNNER_NAME:?}"
RUNNER_DIR="${RUNNER_DIR:-/etc/gitlab-runner}"  # set only by the tests
DIR="$RUNNER_DIR/azure/$RUNNER_NAME"
PFX="$DIR/client.pfx"

case "$RUNNER_NAME" in
  plan | apply) ;;
  *) echo "RUNNER_NAME $RUNNER_NAME has no certificate" >&2; exit 2 ;;
esac

umask 077
WORK="$(mktemp -d "${TMPDIR:-/root}/cert.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
# An existing file is kept; replacing it is a rotation (runbook section 12).
if [ ! -f "$PFX" ]; then
  mkdir -p "$DIR"
  chmod 0700 "$DIR"
  openssl req -x509 -newkey rsa:4096 -nodes -days 365 -subj "/CN=$RUNNER_NAME@$(hostname)" \
    -keyout "$WORK/key.pem" -out "$WORK/new.pem"
  openssl pkcs12 -export -keypbe PBE-SHA1-3DES -certpbe PBE-SHA1-3DES -macalg sha1 -passout pass: \
    -inkey "$WORK/key.pem" -in "$WORK/new.pem" -out "$PFX.new"
  chmod 0600 "$PFX.new"
  mv "$PFX.new" "$PFX"
fi
openssl pkcs12 -in "$PFX" -passin pass: -nokeys -clcerts -out "$WORK/cert.pem"
openssl x509 -in "$WORK/cert.pem" -enddate
