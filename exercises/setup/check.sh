#!/usr/bin/env bash
# Setup check. Usage: ./check.sh <gitlab-host> <resource-group> <subscription-id>

set -u

EXPECTED_TOFU="1.13.10"
INIT_TIMEOUT="${CHECK_INIT_TIMEOUT:-120}"
GITLAB_TIMEOUT="${CHECK_GITLAB_TIMEOUT:-15}"
AZ_TIMEOUT="${CHECK_AZ_TIMEOUT:-60}"
VERSION_TIMEOUT=30

FAILED=0
WORKDIR=""
TIMED_OUT=0

ok() {
  echo "OK $1"
}

fail() {
  echo "ERROR $1: $2"
  FAILED=1
}

cleanup() {
  if [ -n "$WORKDIR" ] && [ -d "$WORKDIR" ]; then
    rm -rf "$WORKDIR"
  fi
}
trap cleanup EXIT
trap 'cleanup; exit 130' INT TERM

# run_timeout <seconds> <outfile> <command...>: like GNU timeout, which macOS lacks.
run_timeout() {
  local secs="$1" outfile="$2" cmdpid wpid rc
  shift 2
  TIMED_OUT=0
  rm -f "$outfile.timeout"
  "$@" >"$outfile" 2>&1 </dev/null &
  cmdpid=$!
  (
    sleep "$secs" &
    spid=$!
    trap 'kill "$spid" 2>/dev/null; exit 0' TERM
    wait "$spid"
    : >"$outfile.timeout"
    pkill -P "$cmdpid" 2>/dev/null
    kill "$cmdpid" 2>/dev/null
    sleep 2
    kill -9 "$cmdpid" 2>/dev/null
  ) >/dev/null 2>&1 &
  wpid=$!
  wait "$cmdpid" 2>/dev/null
  rc=$?
  kill "$wpid" 2>/dev/null
  wait "$wpid" 2>/dev/null
  if [ -e "$outfile.timeout" ]; then
    TIMED_OUT=1
  fi
  return "$rc"
}

if [ "$#" -ne 3 ]; then
  echo "ERROR usage: Please call it like this: ./check.sh <gitlab-host> <resource-group> <subscription-id>"
  exit 2
fi

GITLAB_HOST="$1"
RESOURCE_GROUP="$2"
SUBSCRIPTION="$3"

# Plain names only: they end up in a URL and in command arguments.
case "$GITLAB_HOST" in
  "" | *[!A-Za-z0-9.:-]*)
    echo "ERROR usage: The GitLab host may only contain letters, digits, dots, colons and hyphens (without https://)."
    exit 2
    ;;
esac
case "$RESOURCE_GROUP" in
  "" | *[!A-Za-z0-9._\(\)-]*)
    echo "ERROR usage: The resource group name contains invalid characters."
    exit 2
    ;;
esac
GUID_RE='^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$'
if [[ ! "$SUBSCRIPTION" =~ $GUID_RE ]]; then
  echo "ERROR usage: The subscription ID does not have the form 00000000-0000-0000-0000-000000000000 (see invitation)."
  exit 2
fi

WORKDIR="$(mktemp -d "${TMPDIR:-/tmp}/course-check.XXXXXX" 2>/dev/null)"
if [ -z "$WORKDIR" ] || [ ! -d "$WORKDIR" ]; then
  echo "ERROR usage: Could not create a temporary directory."
  exit 2
fi

# --- Step 1: tofu version ---------------------------------------------------
STEP="tofu version"
if ! command -v tofu >/dev/null 2>&1; then
  fail "$STEP" "tofu not found. Please install OpenTofu $EXPECTED_TOFU (see README) and open a new terminal."
else
  run_timeout "$VERSION_TIMEOUT" "$WORKDIR/version.out" tofu version
  rc=$?
  first_line="$(head -n 1 "$WORKDIR/version.out" 2>/dev/null | tr -cd 'A-Za-z0-9. _-')"
  if [ "$TIMED_OUT" -eq 1 ]; then
    fail "$STEP" "no response within $VERSION_TIMEOUT seconds. Please check whether a proxy or security software blocks tofu."
  elif [ "$rc" -ne 0 ]; then
    fail "$STEP" "tofu version ended with exit code $rc. Please check the installation."
  elif printf '%s\n' "$first_line" | grep -Eq "^OpenTofu v${EXPECTED_TOFU//./\\.}( |$)"; then
    ok "$STEP"
  else
    fail "$STEP" "found: '$first_line', expected: OpenTofu v$EXPECTED_TOFU. Please install exactly this version."
  fi
fi

# --- Step 2: az account show ------------------------------------------------
STEP="az account show"
if ! command -v az >/dev/null 2>&1; then
  fail "$STEP" "az not found. Please install Azure CLI 2.76 or newer (see README)."
else
  run_timeout "$AZ_TIMEOUT" "$WORKDIR/az-account.out" az account show --subscription "$SUBSCRIPTION"
  rc=$?
  if [ "$TIMED_OUT" -eq 1 ]; then
    fail "$STEP" "no response within $AZ_TIMEOUT seconds. Please check the proxy settings."
  elif [ "$rc" -eq 0 ]; then
    ok "$STEP"
  else
    fail "$STEP" "not signed in, or the subscription from the invitation is not visible for this sign-in. Please run 'az login --tenant <Sandbox-Tenant-ID>' (see README) and check the subscription ID."
  fi
fi

# --- Step 3: az group show --------------------------------------------------
STEP="az group show"
if ! command -v az >/dev/null 2>&1; then
  fail "$STEP" "az not found (see previous step)."
else
  run_timeout "$AZ_TIMEOUT" "$WORKDIR/az-group.out" az group show --subscription "$SUBSCRIPTION" --name "$RESOURCE_GROUP" --query name --output tsv
  rc=$?
  if [ "$TIMED_OUT" -eq 1 ]; then
    fail "$STEP" "no response within $AZ_TIMEOUT seconds. Please check the proxy settings."
  elif [ "$rc" -eq 0 ]; then
    ok "$STEP"
  else
    fail "$STEP" "resource group '$RESOURCE_GROUP' cannot be read in the given subscription. Please check the name, the subscription ID and the sign-in (correct account)."
  fi
fi

# --- Step 4: tofu init (azurerm download) -------------------------------------
STEP="tofu init"
if ! command -v tofu >/dev/null 2>&1; then
  fail "$STEP" "tofu not found (see first step)."
else
  INIT_DIR="$WORKDIR/init"
  mkdir -p "$INIT_DIR"
  cat >"$INIT_DIR/main.tf" <<'EOF'
terraform {
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.81"
    }
  }
}
EOF
  init_in_dir() {
    cd "$INIT_DIR" || return 1
    TF_IN_AUTOMATION=1 TF_INPUT=0 tofu init -input=false -no-color
  }
  run_timeout "$INIT_TIMEOUT" "$WORKDIR/init.out" init_in_dir
  rc=$?
  if [ "$TIMED_OUT" -eq 1 ]; then
    fail "$STEP" "not finished within $INIT_TIMEOUT seconds. The provider download is probably blocked by the proxy (registry.opentofu.org, github.com)."
  elif [ "$rc" -eq 0 ]; then
    ok "$STEP"
  elif grep -Eqi 'x509|certificate' "$WORKDIR/init.out" 2>/dev/null; then
    fail "$STEP" "Certificate problem: a company proxy probably inspects HTTPS traffic (TLS inspection) with its own root certificate. Please ask your IT for the root CA file (see README) and send us this ERROR line."
  else
    fail "$STEP" "provider download failed (exit code $rc). Please check the proxy allow list for registry.opentofu.org and github.com."
  fi
  rm -rf "$INIT_DIR"
fi

# --- Step 5: GitLab over HTTPS ------------------------------------------------
STEP="GitLab reachable"
if ! command -v curl >/dev/null 2>&1; then
  fail "$STEP" "curl not found."
else
  # Any HTTP answer (including 302 to the sign-in page) proves reachability.
  run_timeout "$GITLAB_TIMEOUT" "$WORKDIR/curl.out" \
    curl --silent --show-error --output /dev/null \
    --connect-timeout "$GITLAB_TIMEOUT" --max-time "$GITLAB_TIMEOUT" \
    "https://$GITLAB_HOST/users/sign_in"
  rc=$?
  if [ "$TIMED_OUT" -eq 1 ]; then
    fail "$STEP" "no response from $GITLAB_HOST within $GITLAB_TIMEOUT seconds. Please check the network and proxy."
  elif [ "$rc" -eq 0 ]; then
    ok "$STEP"
  elif [ "$rc" -eq 60 ] || [ "$rc" -eq 35 ] || [ "$rc" -eq 51 ] || [ "$rc" -eq 58 ]; then
    fail "$STEP" "Certificate problem: a company proxy probably inspects HTTPS traffic (TLS inspection) with its own root certificate. Please ask your IT for the root CA file (see README) and send us this ERROR line."
  else
    fail "$STEP" "$GITLAB_HOST is not reachable over HTTPS (curl exit code $rc). Please check the network, proxy and host name."
  fi
fi

if [ "$FAILED" -ne 0 ]; then
  exit 1
fi
exit 0
