#!/bin/sh
# Prints the runner entries of config.toml as JSON lines, never a token.
set -eu
python3 - /etc/gitlab-runner/config.toml <<'PY'
import json
import sys
import tomllib

SHOWN_ENV = {"ARM_CLIENT_ID", "ARM_TENANT_ID", "ARM_CLIENT_CERTIFICATE_PATH"}
WITHHELD = "<withheld>"


def safe(value):
    text = value if isinstance(value, str) else json.dumps(value)
    return WITHHELD if "glrt-" in text or "token" in text.lower() else value


try:
    with open(sys.argv[1], "rb") as handle:
        config = tomllib.load(handle)
except Exception as error:  # any unreadable config is a failure, never "no runners"
    print(f"ERROR: cannot read {sys.argv[1]}: {type(error).__name__}", file=sys.stderr)
    sys.exit(1)

runners = config.get("runners", [])
print(f"BEGIN runners={len(runners)} concurrent={safe(config.get('concurrent'))}")
for runner in runners:
    docker = runner.get("docker", {}) or {}
    environment = {}
    for entry in runner.get("environment", []) or []:
        name, _, value = str(entry).partition("=")
        environment[name] = safe(value) if name in SHOWN_ENV else WITHHELD
    pull_policy = docker.get("pull_policy")
    if isinstance(pull_policy, str):
        pull_policy = [pull_policy]
    row = {
        "name": safe(runner.get("name")),
        "id": runner.get("id"),
        "executor": safe(runner.get("executor")),
        "limit": runner.get("limit"),
        "request_concurrency": runner.get("request_concurrency"),
        "pull_policy": [safe(p) for p in (pull_policy or [])],
        "privileged": docker.get("privileged"),
        "volumes": [safe(v) for v in (docker.get("volumes") or [])],
        "environment": environment,
    }
    print("RUNNER " + json.dumps(row, sort_keys=True))
print(f"END runners={len(runners)}")
PY
