#!/usr/bin/env bash
# Exports setup/course.env as data, never executed; values already set win.

course_env_file="${COURSE_ENV:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/course.env}"
if [[ -f "$course_env_file" ]]; then
  while IFS= read -r course_env_line || [[ -n "$course_env_line" ]]; do
    [[ "$course_env_line" =~ ^([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]] || continue
    course_env_key="${BASH_REMATCH[1]}"
    course_env_value="${BASH_REMATCH[2]}"
    [[ -n "${!course_env_key:-}" ]] && continue
    course_env_value="${course_env_value%\"}"
    course_env_value="${course_env_value#\"}"
    export "$course_env_key=$course_env_value"
  done <"$course_env_file"
fi
unset course_env_file course_env_line course_env_key course_env_value
