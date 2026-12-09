"""Test-only stand-in for the Azure CLI (run-command and rest); never contacts Azure."""
import hashlib
import json
import os
import shutil
import signal
import sys
import time
from pathlib import Path

STATE = Path(os.environ["AZ_STUB_DIR"])
CONFIG_FILE = STATE / "az_config.json"
CONFIG = json.loads(CONFIG_FILE.read_text()) if CONFIG_FILE.exists() else {}
RC_STATE = STATE / "rc_state.json"


def log(entry):
    with open(STATE / "az_calls.jsonl", "a") as handle:
        handle.write(json.dumps(entry) + "\n")


def option_values(args, name):
    """Values after --name up to the next option."""
    if name not in args:
        return []
    values = []
    for value in args[args.index(name) + 1:]:
        if value.startswith("--") or value == "-o":
            break
        values.append(value)
    return values


def option(args, name):
    values = option_values(args, name)
    return values[0] if values else None


def not_found(kind="ResourceNotFound"):
    print(f"ERROR: ({kind}) The Resource 'Microsoft.Compute/virtualMachines/vm-fake/runCommands/x' under resource "
          f"group 'rg-fake' was not found.\nCode: {kind}\nMessage: The Resource was not found.", file=sys.stderr)
    return 3


def generic_error(text="(AuthorizationFailed) The client does not have authorization to perform this action."):
    print(f"ERROR: {text}", file=sys.stderr)
    return 1


def parameters(args, name):
    """NAME=value pairs after an option; "@-" values come from stdin as in azure-cli."""
    result = {}
    for item in option_values(args, name):
        key, _, value = item.partition("=")
        source = "argv"
        if value == "@-":
            value = sys.stdin.read().rstrip(os.linesep)
            source = "stdin"
        result[key] = (value, source)
    return result


def run_command(verb, args):
    name = option(args, "--name")
    states = json.loads(RC_STATE.read_text()) if RC_STATE.exists() else {}
    state = states.setdefault(name, {"exists": bool(CONFIG.get("leftover")), "created": False, "deletes": 0})
    entry = {"cmd": "run-command", "verb": verb, "args": args}
    if verb == "create":
        public = parameters(args, "--parameters")
        protected = parameters(args, "--protected-parameters")
        entry["protected"] = {key: {"source": source, "sha256": hashlib.sha256(value.encode()).hexdigest()}
                              for key, (value, source) in protected.items()}
        (STATE / f"{name}.params.json").write_text(json.dumps({k: v for k, (v, _) in public.items()}))
        (STATE / f"{name}.protected.json").write_text(json.dumps({k: v for k, (v, _) in protected.items()}))
    log(entry)
    try:
        if verb == "show":
            phase = "before_create" if not state["created"] else ("after_delete" if state["deletes"] else "after_create")
            if phase in CONFIG.get("show_error", []):
                return generic_error(CONFIG.get("show_error_text", "(AuthorizationFailed) The client is not authorized."))
            if not state["exists"]:
                return not_found(CONFIG.get("not_found_code", "ResourceNotFound"))
            if "--expand" in args:
                default = CONFIG.get("instance_view", {"executionState": "Succeeded", "exitCode": 0,
                                                       "output": "fake output", "error": ""})
                view = CONFIG.get("instance_views", {}).get(name, default)
                if view is None:
                    return generic_error("(InternalServerError) instance view unavailable")
                resource = {"name": option(args, "--name"), "provisioningState": "Succeeded", "instanceView": view}
                query = option(args, "--query")
                if query not in (None, "instanceView"):
                    return generic_error(f"stub does not support --query {query}")
                print(json.dumps(view if query == "instanceView" else resource))
                return int(CONFIG.get("view_exit", 0))
            return 0
        if verb == "create":
            script = option(args, "--script")
            if script and script.startswith("@"):
                shutil.copy(script[1:], STATE / "wrapper.sh")
                shutil.copy(script[1:], STATE / f"{name}.sh")
            state["exists"] = True
            state["created"] = True
            return int(CONFIG.get("create_exit", 0))
        if verb == "delete":
            state["deletes"] += 1
            if state["deletes"] <= int(CONFIG.get("delete_failures", 0)):
                return generic_error("(Conflict) The run command is busy.")
            state["exists"] = False
            return 0
        return generic_error(f"stub: unsupported verb {verb}")
    finally:
        RC_STATE.write_text(json.dumps(states))


def default_id(key):
    return "id-" + hashlib.sha256(key.lower().encode()).hexdigest()[:8]


def rest(args):
    method = option(args, "--method")
    url = option(args, "--url")
    body = option(args, "--body")
    if body == "@-":
        body = sys.stdin.read()
    entry = {"cmd": "rest", "method": method, "url": url, "url_parameters": option_values(args, "--url-parameters"),
             "query": option(args, "--query")}
    if method == "POST":
        data = json.loads(body)
        if url.endswith("/invitations"):
            key = data["invitedUserEmailAddress"]
            entry["invited"] = key
            log(entry)
            if key in CONFIG.get("post_fail", []):
                return generic_error("Bad Request")
            print(CONFIG.get("ids", {}).get(key, default_id(key)))
            return 0
        key = data["userPrincipalName"]
        profile = data.get("passwordProfile", {})
        entry.update({"upn": key, "mailNickname": data.get("mailNickname"),
                      "forceChange": profile.get("forceChangePasswordNextSignIn"),
                      "password_sha256": hashlib.sha256(profile.get("password", "").encode()).hexdigest()})
        log(entry)
        if key in CONFIG.get("post_killed", []):
            # Ends like a request killed by a signal, without the shell receiving one.
            os.kill(os.getpid(), signal.SIGTERM)
        if key in CONFIG.get("post_wait", []):
            # Hangs like a slow request until the test interrupts the run.
            deadline = time.time() + 30
            while time.time() < deadline:
                time.sleep(0.05)
            return generic_error("stub: post_wait timed out")
        if key in CONFIG.get("post_fail", []):
            return generic_error("Bad Request")
        print(CONFIG.get("ids", {}).get(key, default_id(key)))
        return 0
    if method == "GET":
        log(entry)
        filters = [p[len("$filter="):] for p in entry["url_parameters"] if p.startswith("$filter=")]
        flt = filters[0] if filters else ""
        for rule in CONFIG.get("get", []):
            if rule["match"] in flt:
                if rule["response"] == "error":
                    return generic_error("(Request_UnsupportedQuery) Unsupported query.")
                print(json.dumps(rule["response"]))
                return int(rule.get("exit", 0))
        print(json.dumps({"value": []}))
        return 0
    if method == "DELETE":
        log(entry)
        object_id = url.rsplit("/", 1)[1]
        if object_id in CONFIG.get("delete_fail", []):
            return generic_error("(Request_ResourceNotFound) Resource does not exist.")
        return 0
    log(entry)
    return generic_error(f"stub: unsupported method {method}")


def main():
    args = sys.argv[2:]
    if args[:2] == ["vm", "run-command"] and len(args) > 2:
        return run_command(args[2], args[3:])
    if args[:1] == ["rest"]:
        return rest(args[1:])
    log({"cmd": "unsupported", "args": args})
    return generic_error("stub: unsupported command")


if __name__ == "__main__":
    sys.exit(main())
