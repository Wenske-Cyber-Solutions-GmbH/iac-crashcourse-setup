"""Test-only stand-ins for gitlab-runner, curl, sha256sum and uname on the runner VM."""
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

STATE = Path(os.environ["VM_STUB_DIR"])
DEFAULT_HELP = """NAME:
   gitlab-runner register - register a new runner
OPTIONS:
   --non-interactive  Run registration unattended [$REGISTER_NON_INTERACTIVE]
   --url value  GitLab instance URL [$CI_SERVER_URL]
   -t value, --token value  Runner token [$CI_SERVER_TOKEN]
   --docker-pull-policy value  Image pull policy: never, if-not-present, always [$DOCKER_PULL_POLICY]
   --docker-disable-cache  Disable all container caching [$DOCKER_DISABLE_CACHE]
"""


def record(name, entry):
    with open(STATE / f"{name}.jsonl", "a") as handle:
        handle.write(json.dumps(entry) + "\n")


def values(args, flag):
    return [args[i + 1] for i, arg in enumerate(args[:-1]) if arg == flag]


def toml_list(items):
    return "[" + ", ".join(json.dumps(item) for item in items) + "]"


def gitlab_runner(args):
    if args[:2] == ["register", "--help"]:
        print(os.environ.get("RUNNER_STUB_HELP", DEFAULT_HELP))
        return 0
    token = os.environ.get("CI_SERVER_TOKEN")
    record("gitlab_runner", {"args": args, "token_sha256": hashlib.sha256(token.encode()).hexdigest() if token else None})
    if os.environ.get("RUNNER_STUB_ECHO_TOKEN") and token:
        print(f"Verifying runner... is valid  runner={token[:8]} token={token}")
    code = int(os.environ.get("RUNNER_STUB_EXIT", "0"))
    if code != 0:
        print("ERROR: Verifying runner... failed", file=sys.stderr)
        return code
    config = Path(os.environ["RUNNER_STUB_CONFIG"])
    volumes = values(args, "--docker-volumes")
    disable_cache = "--docker-disable-cache" in args
    if not disable_cache and not any(volume.split(":")[-1] == "/cache" for volume in volumes):
        volumes.append("/cache")
    entry = (
        "\n[[runners]]\n"
        f"  name = {json.dumps(values(args, '--description')[0])}\n"
        f"  url = {json.dumps(values(args, '--url')[0])}\n"
        f"  id = {int(os.environ.get('RUNNER_STUB_ID', '41'))}\n"
        f"  token = {json.dumps(token or '')}\n"
        "  token_obtained_at = 2026-12-02T08:00:00Z\n"
        f"  executor = {json.dumps(values(args, '--executor')[0])}\n"
        f"  environment = {toml_list(values(args, '--env'))}\n"
        "  [runners.docker]\n"
        f"    image = {json.dumps(values(args, '--docker-image')[0])}\n"
        "    privileged = false\n"
        f"    disable_cache = {'true' if disable_cache else 'false'}\n"
        f"    pull_policy = {toml_list(values(args, '--docker-pull-policy'))}\n"
        f"    volumes = {toml_list(volumes)}\n"
    )
    with open(config, "a") as handle:
        handle.write(entry)
    print("Runner registered successfully.")
    return 0


def curl(args):
    record("curl", {"args": args})
    if os.environ.get("CURL_STUB_EXIT"):
        return int(os.environ["CURL_STUB_EXIT"])
    target = values(args, "-o")[0]
    shutil.copy(STATE / "download.zip", target)
    return 0


def sha256sum(args):
    if args == ["-c", "-"]:
        line = sys.stdin.read()
        record("sha256sum", {"check": line.strip()})
        code = int(os.environ.get("SHA_STUB_EXIT", "0"))
        print(f"{line.split()[-1]}: {'OK' if code == 0 else 'FAILED'}")
        return code
    print(f"{'0' * 64}  {args[-1]}")
    return 0


def main():
    name, args = sys.argv[1], sys.argv[2:]
    if name == "gitlab-runner":
        return gitlab_runner(args)
    if name == "curl":
        return curl(args)
    if name == "sha256sum":
        return sha256sum(args)
    if name == "uname":
        print(os.environ.get("UNAME_STUB", "x86_64"))
        return 0
    print(f"stub: unsupported {name}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
