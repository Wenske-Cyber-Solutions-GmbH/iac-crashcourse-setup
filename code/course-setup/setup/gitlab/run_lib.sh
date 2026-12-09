#!/usr/bin/env bash
# Runs a script on a VM via a run command; callers use `|| rc=$?`, so each step checks its own status.

RC_LIB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../course_env.sh
source "$RC_LIB_DIR/../course_env.sh"
: "${AZ_SUBSCRIPTION:?set AZ_SUBSCRIPTION}"
RC_NAME=""
RC_CREATED=0
RC_WORK=""
RC_RG=""
RC_VM=""
# Set by callers whose output holds no secret, to keep a copy of the result.
RC_VIEW_FILE=""

require_gitlab_vm() {
  : "${GITLAB_VM_RG:?set GITLAB_VM_RG}" "${GITLAB_VM_NAME:?set GITLAB_VM_NAME}"
}

rc_az() {
  az vm run-command "$1" -g "$RC_RG" --vm-name "$RC_VM" --name "$RC_NAME" \
    --subscription "$AZ_SUBSCRIPTION" "${@:2}"
}

# 0 if the run command exists, 1 if Azure says it's missing, 2 on any other error.
rc_state() {
  local err status
  err="$(rc_az show -o none 2>&1 >/dev/null)" && status=0 || status=$?
  case "$status" in
    0)
      return 0
      ;;
    3)
      if grep -Eq '(^|[^A-Za-z])ResourceNotFound([^A-Za-z]|$)' <<<"$err"; then
        return 1
      fi
      ;;
  esac
  printf 'az vm run-command show failed (exit %s): %s\n' "$status" "$err" >&2
  return 2
}

# Deletes the run command and checks that it's gone.
rc_delete() {
  local attempt state
  for attempt in 1 2 3; do
    rc_az delete --yes >/dev/null 2>&1 || true
    state=0
    rc_state || state=$?
    case "$state" in
      1) return 0 ;;
      0) echo "run command $RC_NAME still exists (attempt $attempt of 3)" >&2 ;;
      *) echo "could not confirm the deletion of run command $RC_NAME (attempt $attempt of 3)" >&2 ;;
    esac
    sleep 3
  done
  return 1
}

rc_cleanup() {
  local status=$?
  if [[ -n "$RC_WORK" ]]; then
    rm -rf "$RC_WORK"
  fi
  if [[ "$RC_CREATED" == 1 ]]; then
    if ! rc_delete; then
      echo "ERROR: run command $RC_NAME could not be deleted. Delete it by hand now; its output may hold one-time passwords." >&2
      exit 1
    fi
    echo "run command $RC_NAME deleted"
  fi
  exit "$status"
}

# rc_begin <resource-group> <vm-name> <run-command-name>; fails if the name is taken.
rc_begin() {
  local state
  [[ -n "$1" && -n "$2" && -n "$3" ]] || { echo "ERROR: run command target incomplete" >&2; return 1; }
  RC_RG="$1"
  RC_VM="$2"
  RC_NAME="$3"
  umask 077
  RC_WORK="$(mktemp -d)" || { echo "ERROR: could not create a temporary directory" >&2; return 1; }
  trap rc_cleanup EXIT
  state=0
  rc_state || state=$?
  case "$state" in
    1) return 0 ;;
    0)
      echo "ERROR: a run command named $RC_NAME already exists. Check and delete it first." >&2
      return 1
      ;;
    *)
      echo "ERROR: could not check whether a run command named $RC_NAME exists; nothing was run." >&2
      return 1
      ;;
  esac
}

# Shows the result; succeeds only if the script on the VM exited 0.
rc_finish() {
  local create_status="$1" show_status=0 result_status=0
  rc_az show --expand instanceView --query instanceView -o json > "$RC_WORK/view.json" || show_status=$?
  python3 "$RC_LIB_DIR/run_result.py" < "$RC_WORK/view.json" || result_status=$?
  if [[ -n "$RC_VIEW_FILE" && "$show_status" == 0 ]]; then
    cp "$RC_WORK/view.json" "$RC_VIEW_FILE" || { echo "ERROR: could not keep the run command's result" >&2; return 1; }
  fi
  if [[ "$create_status" != 0 ]]; then
    echo "ERROR: az vm run-command create failed (exit $create_status)." >&2
    return 1
  fi
  if [[ "$show_status" != 0 ]]; then
    echo "ERROR: az vm run-command show failed (exit $show_status)." >&2
    return 1
  fi
  if [[ "$result_status" != 0 ]]; then
    return 1
  fi
  return 0
}

# run_rendered <run-command-name> <rendered.rb>
run_rendered() {
  local rb="$2" create_status
  require_gitlab_vm || return 1
  rc_begin "$GITLAB_VM_RG" "$GITLAB_VM_NAME" "$1" || return 1
  # gitlab-rails runs as git, so the script goes into a private temp dir owned by git.
  if ! {
    echo '#!/bin/sh'
    echo 'set -eu'
    echo 'dir="$(mktemp -d)"'
    echo 'trap '"'"'rm -rf "$dir"'"'"' EXIT'
    echo 'chown git:git "$dir"'
    echo 'chmod 700 "$dir"'
    echo "cat > \"\$dir/script.rb\" <<'RUBY_EOF'"
    cat "$rb"
    echo 'RUBY_EOF'
    echo 'chown git:git "$dir/script.rb"'
    echo 'chmod 600 "$dir/script.rb"'
    echo 'rc=0'
    echo 'gitlab-rails runner "$dir/script.rb" || rc=$?'
    echo 'exit "$rc"'
  } > "$RC_WORK/wrapper.sh"; then
    echo "ERROR: could not write the wrapper script" >&2
    return 1
  fi
  RC_CREATED=1
  create_status=0
  rc_az create --script @"$RC_WORK/wrapper.sh" --async-execution false --timeout-in-seconds 600 -o none \
    || create_status=$?
  rc_finish "$create_status"
}

# True for a comma-separated list of two-digit numbers.
is_numbers() { [[ "$1" =~ ^[0-9]{2}(,[0-9]{2})*$ ]]; }
