#!/usr/bin/env python3
"""Sets up the GitLab runners in Azure (and, if wanted, a new GitLab server), the GitLab template
projects and, if wanted, the course environment. Asks for every value, one at a time.

    python3 setup.py          set up, or continue after a stop
    python3 setup.py remove   remove parts or everything

Answers (never tokens or passwords) are kept in .setup/state.json. After a stop, run the same
command again: finished steps are skipped and your answers come back as defaults.
"""
import csv
import datetime
import getpass
import ipaddress
import json
import os
import re
import secrets
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CODE = ROOT / "code"
AZURE_STACK = CODE / "azure"
GITLAB_DIR = CODE / "gitlab"
COURSE_DIR = CODE / "course-setup" / "setup"
COURSE_STACK = COURSE_DIR / "course-setup"
COURSE_INFRA = CODE / "azure-infra-course"
EXERCISES = ROOT / "exercises"
WORK = ROOT / ".setup"
HANDOVER = WORK / "handover"

TAG = "v1.0.0"
COURSE_GROUP = "iac-course"
COURSE_INTERNAL_GROUP = "iac-course-internal"
# vCPUs of the default VM sizes (Standard_D4s_v6 for GitLab, Standard_D2s_v6 per runner).
VCPUS = {"gitlab": 4, "runner": 2}
NOT_PUBLIC = [ipaddress.IPv4Network(n) for n in
              ("0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12",
               "192.168.0.0/16")]
ACCOUNT_BATCH = 5
# Each stack keeps its OpenTofu state in its own private GitLab project in the template group.
STATE_PROJECTS = {"azure": "infra-base", "course-setup": "infra-course"}
BACKEND = """terraform {{
  # GitLab-managed state, written by setup.py. The password is never in this file; it comes from
  # the environment variable TF_HTTP_PASSWORD.
  backend "http" {{
    address        = "{base}"
    lock_address   = "{base}/lock"
    unlock_address = "{base}/lock"
    lock_method    = "POST"
    unlock_method  = "DELETE"
    retry_wait_min = 5
    username       = "api"
  }}
}}
"""
  # the run-command output keeps only 4 KB; this many one-time passwords fit

TOOLS = {
    "az": "Azure CLI: https://learn.microsoft.com/cli/azure/install-azure-cli",
    "tofu": "OpenTofu: https://opentofu.org/docs/intro/install/",
    "git": "Git: https://git-scm.com/downloads",
    "bash": "Bash (macOS and Linux have it)",
    "ssh-keygen": "OpenSSH (macOS and Linux have it)",
    "openssl": "OpenSSL (macOS and Linux have it)",
}


class Stop(Exception):
    """Ends the run with a message; a later run continues at the step that stopped."""


class Finish(Exception):
    """Ends the run early and normally."""


# ---------------------------------------------------------------- answers

class State:
    def __init__(self, path):
        self.path = path
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        self.a = data.get("answers", {})
        self.done = data.get("done", [])

    def save(self):
        self.path.parent.mkdir(mode=0o700, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"answers": self.a, "done": self.done}, indent=2), encoding="utf-8")
        os.chmod(tmp, 0o600)
        tmp.replace(self.path)

    def unmark(self, *names):
        """Forgets finished steps (a name ending in ':' covers all its parts), so setup builds them again."""
        self.done = [d for d in self.done if not any(d == n or (n.endswith(":") and d.startswith(n)) for n in names)]
        self.save()

    def mark(self, name):
        if name not in self.done:
            self.done.append(name)
            self.save()


# ---------------------------------------------------------------- checks of single answers
# Each takes the typed text and returns the value to keep, or raises ValueError with the reason.

def p_text(value):
    if not re.fullmatch(r"[^,\n\r\t<>\"]{1,100}", value):
        raise ValueError("1 to 100 characters, no commas, quotes or angle brackets.")
    return value


def p_slug(value):
    if not re.fullmatch(r"[a-z][a-z0-9]{1,11}", value):
        raise ValueError("2 to 12 lowercase letters and digits, starting with a letter.")
    return value


def p_group(value):
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,62}", value):
        raise ValueError("lowercase letters, digits, '.', '-' and '_'.")
    return value


def p_region(value):
    if not re.fullmatch(r"[a-z][a-z0-9]+", value):
        raise ValueError("an Azure region name such as germanywestcentral or swedencentral.")
    return value


def p_tenant(value):
    if re.fullmatch(r"[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", value) or \
            re.fullmatch(r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+", value):
        return value
    raise ValueError("a tenant ID (GUID) or a domain such as contoso.onmicrosoft.com.")


def p_email(value):
    if not re.fullmatch(r"[^@\s,<>\"']+@[^@\s,<>\"']+\.[A-Za-z]{2,}", value):
        raise ValueError("an e-mail address such as name@example.com.")
    return value


def p_emails(value):
    items = [v.strip() for v in value.split(",") if v.strip()]
    if not items:
        raise ValueError("at least one e-mail address.")
    return [p_email(v) for v in items]


def p_cidrs(value):
    """IPv4 addresses or ranges of /24 or narrower; a bare address becomes /32."""
    result = []
    for item in (v.strip() for v in value.split(",")):
        if not item:
            continue
        if "/" not in item:
            item += "/32"
        try:
            net = ipaddress.IPv4Network(item, strict=True)
        except ValueError:
            raise ValueError(f"{item} is not an IPv4 address or range (for example 203.0.113.10).") from None
        if net.prefixlen < 24:
            raise ValueError(f"{item} is too broad; use /24 or narrower.")
        if any(net.subnet_of(private) for private in NOT_PUBLIC):
            raise ValueError(f"{item} is a private address; GitLab sees your public one.")
        result.append(str(net))
    return result


def p_url(value):
    value = value.rstrip("/")
    parsed = urllib.parse.urlparse(value)
    if parsed.scheme != "https" or not parsed.hostname or parsed.path or parsed.query:
        raise ValueError("the https:// address of GitLab without a path, for example https://gitlab.example.com.")
    return value


def p_dns_label(value):
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,61}[a-z0-9]", value):
        raise ValueError("3 to 63 lowercase letters, digits and hyphens, starting with a letter.")
    return value


def p_hhmm(value):
    if not re.fullmatch(r"([01][0-9]|2[0-3])[0-5][0-9]", value):
        raise ValueError("a time as HHMM, for example 2000.")
    return value


def p_int(low, high):
    def check(value):
        if not re.fullmatch(r"[0-9]+", value) or not low <= int(value) <= high:
            raise ValueError(f"a whole number from {low} to {high}.")
        return int(value)
    return check


def p_future_date(value):
    try:
        day = datetime.date.fromisoformat(value)
    except ValueError:
        raise ValueError("a date as YYYY-MM-DD.") from None
    if day <= datetime.date.today():
        raise ValueError("a date after today.")
    return value


def p_ssh_key_path(value):
    path = Path(value).expanduser()
    if path.suffix != ".pub":
        raise ValueError("the public key file, ending in .pub.")
    return str(path)


# ---------------------------------------------------------------- terminal

def say(text=""):
    print(text, flush=True)


def heading(number, total, title):
    say()
    say(f"Step {number} of {total}: {title}")
    say("-" * (len(title) + 14))


def shown(value):
    if isinstance(value, list):
        return ", ".join(str(v) for v in value)
    return str(value)


def read_line(prompt):
    try:
        line = input(prompt)
    except EOFError:
        raise Stop("input ended") from None
    if not sys.stdin.isatty():
        say(line)  # keeps a piped run readable
    return line.strip()


def ask(s, key, question, default=None, parse=None, allow_empty=False):
    """Asks once; Enter keeps the saved answer or the default. '-' clears an optional answer."""
    current = s.a.get(key, default)
    while True:
        hint = f" [{shown(current)}]" if current not in (None, "", []) else ""
        raw = read_line(f"  {question}{hint}: ")
        if raw == "" and current not in (None, "", []):
            value = current
        elif raw in ("", "-") and allow_empty:
            value = [] if isinstance(current, list) else ""
        elif raw == "":
            say("    An answer is needed.")
            continue
        else:
            try:
                value = parse(raw) if parse else raw
            except ValueError as err:
                say(f"    Expected {err}")
                continue
        s.a[key] = value
        s.save()
        return value


def choose(s, key, question, options, default):
    """options: [(value, label)]; the answer is the value."""
    say(f"  {question}")
    for number, (_, label) in enumerate(options, 1):
        say(f"    {number}) {label}")
    values = [v for v, _ in options]
    current = s.a.get(key, default)
    default_number = values.index(current) + 1 if current in values else None
    while True:
        hint = f" [{default_number}]" if default_number else ""
        raw = read_line(f"  Choose a number{hint}: ")
        if raw == "" and default_number:
            raw = str(default_number)
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            s.a[key] = values[int(raw) - 1]
            s.save()
            return s.a[key]
        say(f"    Expected a number from 1 to {len(options)}.")


def confirm(question, default=True):
    hint = "[Y/n]" if default else "[y/N]"
    while True:
        raw = read_line(f"  {question} {hint}: ").lower()
        if raw == "":
            return default
        if raw in ("y", "yes"):
            return True
        if raw in ("n", "no"):
            return False
        say("    Expected y or n.")


# ---------------------------------------------------------------- commands

def run(cmd, cwd=None, env=None, capture=False, check=True, stdout=None, quiet=False):
    """Runs a command; its arguments never hold a secret, so it is printed as it runs."""
    if not quiet:
        where = f" (in {Path(cwd).relative_to(ROOT)})" if cwd and Path(cwd).is_relative_to(ROOT) else ""
        say(f"  $ {shlex.join(str(c) for c in cmd)}{where}")
    proc = subprocess.run([str(c) for c in cmd], cwd=cwd, env=env, text=True,
                          stdout=stdout or (subprocess.PIPE if capture else None),
                          stderr=subprocess.PIPE if capture else None)
    if check and proc.returncode != 0:
        detail = (proc.stderr or "").strip()[-800:] if capture else ""
        raise Stop(f"{Path(str(cmd[0])).name} {cmd[1] if len(cmd) > 1 else ''} failed (exit {proc.returncode})"
                   + (f":\n{detail}" if detail else "; see the messages above."))
    return proc


def az_json(*args, check=True):
    proc = run(["az", *args, "--output", "json"], capture=True, check=check, quiet=True)
    if proc.returncode != 0:
        return None
    return json.loads(proc.stdout or "null")


def plan_counts(plan_json):
    """Counts of the planned changes, from `tofu show -json <plan>`."""
    counts = {"add": 0, "change": 0, "destroy": 0}
    for change in plan_json.get("resource_changes", []):
        actions = change["change"]["actions"]
        if "create" in actions:
            counts["add"] += 1
        if "delete" in actions:
            counts["destroy"] += 1
        if actions == ["update"]:
            counts["change"] += 1
    return counts


def write_private(path, text):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        os.chmod(path, 0o600)
        handle.write(text)


def participants_csv(rows):
    lines = ["nn,name,email"] + [f"{nn},{name},{email}" for nn, name, email in rows]
    return "\n".join(lines) + "\n"


def read_participants(path):
    """Rows (nn, name, email) of a participants CSV; the header is optional."""
    rows = []
    with open(path, newline="", encoding="utf-8") as handle:
        for index, row in enumerate(csv.reader(handle)):
            if not row or (index == 0 and [c.strip().lower() for c in row] == ["nn", "name", "email"]):
                continue
            if len(row) != 3:
                raise ValueError(f"line {index + 1}: expected nn,name,email")
            nn, name, email = (c.strip() for c in row)
            if not re.fullmatch(r"[0-9]{2}", nn):
                raise ValueError(f"line {index + 1}: nn must be two digits")
            p_text(name)
            p_email(email)
            rows.append((nn, name, email))
    numbers = [r[0] for r in rows]
    if len(set(numbers)) != len(numbers):
        raise ValueError("participant numbers must be unique")
    if "00" not in numbers:
        raise ValueError("row 00 (the trainer's test participant) is missing")
    return sorted(rows)


def batches(items, size):
    return [items[i:i + size] for i in range(0, len(items), size)]


def marked(item):
    """True if GitLab has marked a group or project for deletion (delayed deletion)."""
    return bool(item.get("marked_for_deletion_on") or item.get("marked_for_deletion_at"))


def server_script(*rubies):
    """A shell script that runs Ruby files one after another with gitlab-rails, as the run commands do."""
    lines = ["#!/bin/sh", "set -eu", 'dir="$(mktemp -d)"', "trap 'rm -rf \"$dir\"' EXIT",
             'chown git:git "$dir"', 'chmod 700 "$dir"']
    for ruby in rubies:
        lines += ["cat > \"$dir/script.rb\" <<'RUBY_EOF'", ruby.rstrip("\n"), "RUBY_EOF",
                  'chown git:git "$dir/script.rb"', 'chmod 600 "$dir/script.rb"',
                  'gitlab-rails runner "$dir/script.rb"']
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- the wizard

class Wizard:
    def __init__(self, state):
        self.s = state
        self.token = None
        self.token_ours = False
        self._vms_started = False

    # ----- helpers that need the answers

    @property
    def new_gitlab(self):
        return self.s.a.get("gitlab_mode") == "new"

    def remote(self, stack):
        return bool(self.s.a.get("remote_state", {}).get(stack.name))

    def backend_env(self, stack, env=None):
        """Local state: no backend.tf. GitLab state: backend.tf with the address, the token only in
        TF_HTTP_PASSWORD."""
        env = dict(env or os.environ)
        backend = stack / "backend.tf"
        if not self.remote(stack):
            backend.unlink(missing_ok=True)
            return env
        base = (f"{self.gitlab_url()}/api/v4/projects/{self.s.a['state_project_ids'][stack.name]}"
                "/terraform/state/default")
        text = BACKEND.format(base=base)
        if not backend.exists() or backend.read_text(encoding="utf-8") != text:
            backend.write_text(text, encoding="utf-8")
        return dict(env, TF_HTTP_PASSWORD=self.get_token())

    def tofu(self, stack, *args, env=None, **kwargs):
        return run(["tofu", *args], cwd=stack, env=self.backend_env(stack, env), **kwargs)

    def outputs(self):
        """Outputs of code/azure, kept with the answers so no GitLab is needed to read them."""
        if "outputs" not in self.s.a:
            proc = self.tofu(AZURE_STACK, "output", "-json", capture=True, quiet=True)
            self.s.a["outputs"] = {k: v["value"] for k, v in json.loads(proc.stdout).items()}
            self.s.save()
        return self.s.a["outputs"]

    def has_resources(self, stack):
        if not self.remote(stack) and not (stack / "terraform.tfstate").exists():
            return False
        self.tofu(stack, "init", "-input=false", "-no-color", capture=True, quiet=True)
        try:
            listed = self.tofu(stack, "state", "list", capture=True, quiet=True).stdout
        except Stop as err:
            if "No state file was found" in str(err):
                return False  # nothing was ever written (or the state project is gone): no resources
            raise
        return bool(listed.strip())

    def gitlab_url(self):
        return self.s.a["gitlab_url"] if not self.new_gitlab else self.outputs()["gitlab_url"]

    def plan_and_apply(self, stack, var_file, what, minutes, env=None, destroy=False, extra=()):
        plan = WORK / f"{stack.name}.tfplan"
        self.tofu(stack, "init", "-input=false", "-no-color", env=env, capture=True)
        self.tofu(stack, "plan", "-input=false", f"-var-file={var_file}", f"-out={plan}",
                  *(["-destroy"] if destroy else []), *extra, env=env)
        shown_plan = self.tofu(stack, "show", "-json", plan, env=env, capture=True, quiet=True)
        counts = plan_counts(json.loads(shown_plan.stdout))
        say()
        say(f"  Plan: {counts['add']} to add, {counts['change']} to change, {counts['destroy']} to destroy.")
        if not any(counts.values()):
            say("  Nothing to change.")
            plan.unlink()
            return
        if counts["destroy"] and not destroy:
            say("  WARNING: the plan deletes resources. Read the plan above before you continue.")
        if destroy:
            question = f"Delete {what} now? This cannot be undone. It takes about {minutes} minutes."
        else:
            question = f"Create {what} now? It takes about {minutes} minutes."
        if not confirm(question, default=not counts["destroy"]):
            plan.unlink()
            raise Stop("nothing was changed in Azure.")
        self.tofu(stack, "apply", "-input=false", plan, env=env)
        plan.unlink(missing_ok=True)
        if stack == AZURE_STACK:
            self.s.a.pop("outputs", None)
            self.s.save()

    def once(self, name, func):
        """A part of a step that must not run twice, such as a push or a runner registration."""
        if name in self.s.done:
            say(f"  ({name.split(':', 1)[1]}: done earlier)")
            return
        func()
        self.s.mark(name)

    def vms_running(self):
        """Starts the VMs if the evening auto-shutdown stopped them; GitLab then needs a few minutes."""
        if self._vms_started:
            return
        out = self.outputs()
        vms = az_json("vm", "list", "-g", out["main_resource_group_name"], "-d",
                      "--query", "[].{id:id, name:name, power:powerState}") or []
        stopped = [vm for vm in vms if vm["power"] != "VM running"]
        if stopped:
            say("  Starting the stopped VMs: " + ", ".join(vm["name"] for vm in stopped))
            run(["az", "vm", "start", "--ids", *[vm["id"] for vm in stopped]])
            if self.new_gitlab and any(vm["name"] == out.get("gitlab_vm_name") for vm in stopped):
                if not wait_for(self.gitlab_url() + "/users/sign_in", minutes=15):
                    raise Stop("GitLab did not come back within 15 minutes after the start; run again.")
        self._vms_started = True

    # ----- GitLab token

    def get_token(self):
        if self.token:
            return self.token
        token = os.environ.pop("GITLAB_TOKEN", "").strip()
        if not token and self.new_gitlab:
            self.vms_running()
            token = self.create_token()
            self.token_ours = True
        if not token:
            say("  The next part needs a GitLab admin token. In GitLab, as an administrator:")
            say("  Avatar > Edit profile > Access tokens > Add new token, expiry tomorrow, scopes")
            say("  api and create_runner (and admin_mode if Admin Mode is on).")
            token = getpass.getpass("  Paste the token (input stays hidden): ").strip()
        self.token = token
        user = self.gitlab("GET", "/user")
        if not user.get("is_admin"):
            raise Stop(f"the token belongs to {user.get('username')}, who is not a GitLab administrator.")
        say(f"  GitLab token works (user {user['username']}).")
        return token

    def create_token(self):
        """A personal access token of root, valid until tomorrow, created on the new GitLab VM."""
        out = self.outputs()
        token = "glpat-" + secrets.token_urlsafe(32)
        ruby = (
            "user = User.find_by_username('root') or abort('no root user')\n"
            "token = user.personal_access_tokens.build(name: 'setup-wizard', "
            "scopes: %w[api create_runner admin_mode], expires_at: Date.tomorrow)\n"
            f"token.set_token('{token}')\n"
            "token.save!\n"
            "puts 'token created'\n"
        )
        say("  Creating a GitLab admin token for this run on the GitLab VM (valid until tomorrow,")
        say("  revoked again at the end of this run).")
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "token.sh"
            write_private(script, server_script(ruby))
            proc = run(["az", "vm", "run-command", "invoke", "-g", out["main_resource_group_name"],
                        "-n", out["gitlab_vm_name"], "--command-id", "RunShellScript",
                        "--scripts", f"@{script}", "--query", "value[0].message", "-o", "tsv"],
                       capture=True, quiet=True)
        if "token created" not in proc.stdout:
            raise Stop("could not create the GitLab token on the VM:\n" + proc.stdout.replace(token, "<token>")[-800:])
        return token

    def revoke_token(self):
        if not self.token:
            return
        if self.token_ours or confirm("Revoke the GitLab token you pasted now (recommended)?"):
            try:
                self.gitlab("DELETE", "/personal_access_tokens/self")
                say("  GitLab token revoked.")
            except Stop as err:
                say(f"  Could not revoke the GitLab token ({err}). Revoke it in GitLab by hand.")
        self.token = None

    def gitlab(self, method, path, data=None, ok=(200, 201, 204)):
        sys.path.insert(0, str(GITLAB_DIR))
        import gitlab_setup  # noqa: E402  (same folder as the template setup)
        api = gitlab_setup.GitLab(self.gitlab_url(), self.token)
        for attempt in range(3 if method == "GET" else 1):
            try:
                status, payload = api.request(method, path, data)
                break
            except gitlab_setup.SetupError as error:
                if method != "GET" or attempt == 2:
                    raise Stop(f"GitLab {method} {path}: {error}") from None
                time.sleep(10)  # a busy GitLab can drop a connection; reading again is safe
        if status == 301:
            # GitLab renames a project or group marked for deletion; follow only within the same API.
            moved = re.search(r"moved permanently to (\S+)", str(payload))
            if moved and moved.group(1).startswith(api.api + "/"):
                path = moved.group(1)[len(api.api):]
                status, payload = api.request(method, path, data)
        if status not in ok:
            raise Stop(f"GitLab {method} {path}: HTTP {status} {str(payload)[:300]}")
        return payload

    # ----- steps

    def step_tools(self):
        if sys.version_info < (3, 11):
            raise Stop("Python 3.11 or later is needed.")
        missing = [f"  {tool}: {hint}" for tool, hint in TOOLS.items() if not shutil.which(tool)]
        if missing:
            raise Stop("install these first, then run again:\n" + "\n".join(missing))
        say(f"  Python {sys.version.split()[0]}, " + run(["tofu", "version"], capture=True, quiet=True).stdout.splitlines()[0]
            + ", " + run(["git", "--version"], capture=True, quiet=True).stdout.strip())

    def step_azure(self):
        s = self.s
        profile = os.environ.get("AZURE_CONFIG_DIR") or str(Path.home() / ".azure")
        say(f"  Azure CLI profile: {profile} (set AZURE_CONFIG_DIR to use another one)")
        account = az_json("account", "show", check=False)
        if account:
            say(f"  Signed in as {account['user']['name']} in tenant {account['tenantId']}.")
        if not account or not confirm("Set up in this tenant?"):
            tenant = ask(s, "tenant", "Tenant ID or primary domain of the target tenant", parse=p_tenant)
            run(["az", "login", "--tenant", tenant])
            account = az_json("account", "show")
        tenant_id = account["tenantId"]
        subs = az_json("account", "list", "--query",
                       f"[?tenantId=='{tenant_id}' && state=='Enabled'].{{id:id, name:name}}")
        if not subs:
            raise Stop(f"no enabled subscription in tenant {tenant_id} for this account.")
        options = [(sub["id"], f"{sub['name']} ({sub['id']})") for sub in subs]
        default = s.a.get("subscription_id", account["id"])
        sub_id = choose(s, "subscription_id", "Which subscription?", options, default)
        run(["az", "account", "set", "--subscription", sub_id])
        s.a["tenant_id"] = tenant_id
        s.save()
        me = az_json("ad", "signed-in-user", "show", "--query", "id", check=False)
        roles = az_json("role", "assignment", "list", "--assignee", me or "", "--scope", f"/subscriptions/{sub_id}",
                        "--include-inherited", "--include-groups", "--query", "[].roleDefinitionName",
                        check=False) if me else None
        if roles is not None and "Owner" not in roles:
            say("  WARNING: you are not Owner of this subscription. The setup creates role assignments")
            say("  and needs Owner (or Contributor plus Role Based Access Control Administrator).")
            if not confirm("Continue anyway?", default=False):
                raise Stop("ask for Owner on the subscription, then run again.")

    def step_settings(self):
        s = self.s
        say("  Resource names come from the project and environment, e.g. rg-<project>-<environment>.")
        ask(s, "project", "Project name", "gitlab", p_slug)
        ask(s, "environment", "Environment name", "course", p_slug)
        ask(s, "location", "Azure region", "germanywestcentral", p_region)
        mode = choose(s, "gitlab_mode", "Which GitLab?", [
            ("new", "Create a new GitLab server in Azure"),
            ("existing", "Use an existing GitLab (only the runners are created in Azure)"),
        ], "new")
        if mode == "new":
            label = ask(s, "dns_label", "DNS name of GitLab (<name>.<region>.cloudapp.azure.com)",
                        f"{s.a['project']}-{s.a['environment']}-{secrets.token_hex(2)}", p_dns_label)
            while not self.dns_free(label):
                say(f"    {label} is taken in {s.a['location']}; choose another.")
                s.a.pop("dns_label")
                label = ask(s, "dns_label", "DNS name of GitLab", None, p_dns_label)
            say("  GitLab answers only to the addresses you list here (HTTPS and SSH).")
            ask(s, "admin_cidrs", "Your public IP address(es), comma-separated", public_ip(), p_cidrs)
            say("  A shared company egress (for example Global Secure Access) opens GitLab to everyone")
            say("  behind it; add one only if you must, for HTTPS only.")
            ask(s, "https_only_cidrs", "Extra addresses for HTTPS only (Enter for none)", [], p_cidrs,
                allow_empty=True)
        else:
            url = ask(s, "gitlab_url", "Address of the existing GitLab", None, p_url)
            if not reachable(url + "/users/sign_in"):
                say(f"  WARNING: {url} does not answer from this machine. The setup needs it later.")
        key_default = next((str(p) for p in (Path.home() / ".ssh/id_ed25519.pub", Path.home() / ".ssh/id_rsa.pub")
                            if p.exists()), str(Path.home() / ".ssh/id_ed25519.pub"))
        say("  The VMs get an SSH public key for emergencies; the private key stays on this machine.")
        key = Path(ask(s, "ssh_key_path", "SSH public key file", key_default, p_ssh_key_path))
        if not key.exists():
            if not confirm(f"{key} does not exist. Create a new key pair there?"):
                raise Stop("an SSH public key is needed.")
            run(["ssh-keygen", "-t", "ed25519", "-f", key.with_suffix(""), "-C", "iac-crashcourse-setup"])
        if not key.read_text(encoding="utf-8").startswith(("ssh-ed25519 ", "ssh-rsa ")):
            raise Stop(f"{key} is not an OpenSSH public key.")
        say("  Every resource group gets a monthly budget with alerts at 80 % and 100 %.")
        ask(s, "budget_amount", "Monthly budget per resource group (subscription currency)", None, p_int(1, 100000))
        ask(s, "budget_emails", "Who gets the budget alerts (e-mail addresses, comma-separated)", None, p_emails)
        say("  The VMs stop every evening to save cost; start them again in the portal when needed.")
        ask(s, "shutdown_time", "Daily auto-shutdown time (HHMM)", "2000", p_hhmm)
        ask(s, "shutdown_timezone", "Time zone of the auto-shutdown", "W. Europe Standard Time")
        self.check_quota()

    def dns_free(self, label):
        s = self.s
        url = (f"https://management.azure.com/subscriptions/{s.a['subscription_id']}/providers/Microsoft.Network/"
               f"locations/{s.a['location']}/CheckDnsNameAvailability?domainNameLabel={label}&api-version=2023-09-01")
        result = az_json("rest", "--method", "get", "--url", url, check=False)
        return True if result is None else bool(result.get("available"))

    def check_quota(self):
        """The VM sizes must be offered to this subscription in the region, with enough free vCPUs."""
        s = self.s
        location = s.a["location"]
        sizes = {"Standard_D2s_v6"} | ({"Standard_D4s_v6"} if self.new_gitlab else set())
        needed = 2 * VCPUS["runner"] + (VCPUS["gitlab"] if self.new_gitlab else 0)
        skus = az_json("vm", "list-skus", "--location", location, "--resource-type", "virtualMachines",
                       "--size", "Standard_D", "--query", "[?contains(name, 's_v6')]", check=False) or []
        offered = {sku["name"] for sku in skus
                   if not any(r.get("type") == "Location" for r in sku.get("restrictions", []))}
        problems = [f"{size} is not available to this subscription in {location}." for size in sorted(sizes - offered)]
        usage = {u["name"]["value"].lower(): int(u["limit"]) - int(u["currentValue"])
                 for u in az_json("vm", "list-usage", "--location", location, check=False) or []}
        free = min(usage.get("standarddsv6family", 0), usage.get("cores", 0))
        say(f"  vCPU quota in {location}: {free} free, {needed} needed.")
        if free < needed:
            problems.append(f"only {free} vCPUs of the Dsv6 quota are free in {location}; {needed} are needed.")
        if problems:
            for problem in problems:
                say(f"  WARNING: {problem}")
            if not confirm("The deployment will fail like this. Continue anyway?", default=False):
                s.a.pop("location", None)
                s.save()
                raise Stop("choose another region (run again) or request quota in the Azure portal.")

    def step_azure_apply(self):
        s = self.s
        tfvars = {
            "subscription_id": s.a["subscription_id"],
            "location": s.a["location"],
            "project": s.a["project"],
            "environment": s.a["environment"],
            "create_gitlab": self.new_gitlab,
            "ssh_public_key": Path(s.a["ssh_key_path"]).read_text(encoding="utf-8").strip(),
            "budget_amount": s.a["budget_amount"],
            "budget_contact_emails": s.a["budget_emails"],
            "shutdown_time": s.a["shutdown_time"],
            "shutdown_timezone": s.a["shutdown_timezone"],
            "runner_sp_certificates": {},
        }
        if self.new_gitlab:
            tfvars.update(dns_label=s.a["dns_label"], admin_cidrs=s.a["admin_cidrs"],
                          https_only_cidrs=s.a["https_only_cidrs"])
        var_file = WORK / "azure.tfvars.json"
        write_private(var_file, json.dumps(tfvars, indent=2))
        what = "the GitLab server and the two runner VMs" if self.new_gitlab else "the two runner VMs"
        self.plan_and_apply(AZURE_STACK, var_file, what, 10)
        out = self.outputs()
        say(f"  Resource group: {out['main_resource_group_name']}; runners send from {out['nat_public_ip']}.")

    def step_gitlab_ready(self):
        url = self.gitlab_url()
        if self.new_gitlab:
            say("  GitLab installs itself on first boot and gets its certificate; this takes 10 to 20 minutes.")
            if not wait_for(url + "/users/sign_in", minutes=40):
                raise Stop(f"{url} did not answer within 40 minutes. Check that your address is in the list "
                           "you gave (with Global Secure Access on, your traffic leaves from another address). "
                           "Then run again.")
            say(f"  GitLab answers at {url}.")
            return
        self.vms_running()
        nat = self.outputs()["nat_public_ip"]
        say(f"  The runners reach GitLab from {nat}. The GitLab firewall must allow HTTPS (443) from")
        say(f"  {nat}/32 to {url}.")
        out = self.outputs()
        while True:
            if not confirm("Is that allowed now?"):
                raise Stop(f"allow HTTPS from {nat}/32 to GitLab, then run again.")
            say("  Testing from the plan runner VM...")
            proc = run(["az", "vm", "run-command", "invoke", "-g", out["main_resource_group_name"],
                        "-n", out["runner_vm_names"]["plan"], "--command-id", "RunShellScript",
                        "--scripts", f"curl -sS -o /dev/null -w 'HTTP=%{{http_code}}' --max-time 20 {url}/users/sign_in",
                        "--query", "value[0].message", "-o", "tsv"], capture=True, check=False, quiet=True)
            if "HTTP=200" in proc.stdout or "HTTP=302" in proc.stdout:
                say("  The runners reach GitLab.")
                return
            say("  The runner VM cannot reach GitLab yet:")
            say("    " + (proc.stdout or proc.stderr).strip().replace("\n", "\n    ")[-600:])

    def step_templates(self):
        s = self.s
        self.vms_running()
        say(f"  This creates the group with the pipeline component (tag {TAG}) and the azure-infra")
        say("  project, and registers the runners plan, apply and ci on the runner VMs.")
        ask(s, "template_group", "GitLab group for the template projects", "iac-template", p_group)
        config = WORK / "gitlab.toml"
        write_private(config, "\n".join([
            f'group = "{s.a["template_group"]}"',
            'runner_identity = "managed"',
            f'gitlab_url = "{self.gitlab_url()}"',
            "",
        ]))
        cmd = [sys.executable, GITLAB_DIR / "gitlab_setup.py", "--config", config]
        run([*cmd, "check"], env=self.backend_env(AZURE_STACK))
        self.get_token()
        env = dict(self.backend_env(AZURE_STACK), GITLAB_TOKEN=self.token)
        self.once("templates:projects", lambda: run([*cmd, "apply"], env=env))
        for key in ("plan", "apply", "ci"):
            self.once(f"templates:runner {key}", lambda key=key: run([*cmd, "runner", key], env=env))
        run([*cmd, "verify"], env=env)

    def step_state(self):
        s = self.s
        self.get_token()
        group = self.gitlab("GET", f"/groups/{urllib.parse.quote(s.a['template_group'], safe='')}")
        ids = s.a.setdefault("state_project_ids", {})
        for stack_name, project in STATE_PROJECTS.items():
            path = f"{s.a['template_group']}/{project}"
            found = self.gitlab("GET", f"/projects/{urllib.parse.quote(path, safe='')}", ok=(200, 404))
            if not found.get("id"):
                found = self.gitlab("POST", "/projects", {
                    "name": project, "path": project, "namespace_id": group["id"], "visibility": "private",
                    "description": "OpenTofu state of the setup; administrators only.",
                    "initialize_with_readme": False})
                say(f"  project {path}: created")
            ids[stack_name] = found["id"]
        s.save()
        if self.remote(AZURE_STACK):
            say("  The state of code/azure is already in GitLab.")
            return
        self.migrate(AZURE_STACK, to_gitlab=True)

    def migrate(self, stack, to_gitlab):
        """Moves the state between the local file and GitLab, and checks that nothing is lost."""
        s = self.s
        before = self.tofu(stack, "state", "list", capture=True, quiet=True).stdout.split()
        s.a.setdefault("remote_state", {})[stack.name] = to_gitlab
        s.save()
        try:
            # Both directions read or write the GitLab copy, so the token is needed either way.
            self.tofu(stack, "init", "-input=false", "-no-color", "-migrate-state", "-force-copy", capture=True,
                      env=dict(os.environ, TF_HTTP_PASSWORD=self.get_token()))
            after = self.tofu(stack, "state", "list", capture=True, quiet=True).stdout.split()
        except Stop:
            s.a["remote_state"][stack.name] = not to_gitlab
            s.save()
            raise
        if sorted(after) != sorted(before):
            s.a["remote_state"][stack.name] = not to_gitlab
            s.save()
            raise Stop(f"the state of {stack.name} differs after the move ({len(before)} before, {len(after)} after).")
        if to_gitlab:
            for name in ("terraform.tfstate", "terraform.tfstate.backup"):
                (stack / name).unlink(missing_ok=True)  # the copy in GitLab is now the only one
        where = f"GitLab project {s.a['template_group']}/{STATE_PROJECTS[stack.name]}" if to_gitlab else "this folder"
        say(f"  State of {stack.name} ({len(after)} resources) is now in {where}.")

    def step_course_choice(self):
        say("  The course environment: one resource group per participant with roles and budget,")
        say("  the GitLab course projects with one OpenTofu folder per participant, and the accounts.")
        if not confirm("Set up the course environment now?"):
            raise Finish("The base setup is complete. Run this command again to add the course later.")

    def step_participants(self):
        s = self.s
        say("  Participant 00 is the trainer's own test participant.")
        path = ask(s, "participants_file", "A participants CSV file (nn,name,email), or Enter to type them",
                   "", allow_empty=True)
        if path:
            try:
                rows = read_participants(Path(path).expanduser())
            except (OSError, ValueError) as err:
                s.a.pop("participants_file")
                s.save()
                raise Stop(f"{path}: {err}") from None
        else:
            count = ask(s, "participant_count", "How many participants, without the trainer", 12, p_int(1, 30))
            rows = [("00", ask(s, "p00_name", "Trainer: name", None, p_text),
                     ask(s, "p00_email", "Trainer: e-mail", None, p_email))]
            for i in range(1, count + 1):
                nn = f"{i:02d}"
                rows.append((nn, ask(s, f"p{nn}_name", f"Participant {nn}: name", None, p_text),
                             ask(s, f"p{nn}_email", f"Participant {nn}: e-mail", None, p_email)))
        write_private(WORK / "participants.csv", participants_csv(rows))
        s.a["numbers"] = [r[0] for r in rows]
        s.save()
        say(f"  {len(rows) - 1} participants plus the trainer, saved in .setup/participants.csv.")
        choose(s, "gitlab_accounts", "Which GitLab accounts do the participants use?", [
            ("own", "Their own existing GitLab accounts (found by e-mail, only added to the course projects)"),
            ("course", "New course accounts course-<nn> with one-time passwords"),
        ], "course" if self.new_gitlab else "own")
        ask(s, "budget_per_group", "Monthly budget per participant resource group", 10, p_int(1, 10000))
        ask(s, "course_budget_emails", "Who gets the course budget alerts", s.a["budget_emails"], p_emails)
        default_expiry = (datetime.date.today() + datetime.timedelta(days=30)).isoformat()
        ask(s, "expires", "Date the GitLab course accounts stop working (YYYY-MM-DD)", default_expiry,
            p_future_date)

    def course_env(self):
        """setup/course.env for the course scripts, written to .setup and found through COURSE_ENV."""
        s, out = self.s, self.outputs()
        values = {
            "AZ_SUBSCRIPTION": s.a["subscription_id"],
            "AZ_TENANT_ID": s.a["tenant_id"],
            "COURSE_GROUP": COURSE_GROUP,
            "COURSE_INTERNAL_GROUP": COURSE_INTERNAL_GROUP,
            "TEMPLATE_GROUP": s.a["template_group"],
            "TF_VAR_subscription_id": s.a["subscription_id"],
        }
        # Without the Azure base (already removed) there are no runner values; the scripts that need
        # them stop on their own check.
        url = out.get("gitlab_url") if self.new_gitlab else s.a.get("gitlab_url")
        if url:
            values["GITLAB_URL"] = url
        if out.get("main_resource_group_name"):
            values.update({
                "RUNNER_VM_RG": out["main_resource_group_name"],
                "PLAN_VM_NAME": out["runner_vm_names"]["plan"],
                "APPLY_VM_NAME": out["runner_vm_names"]["apply"],
                "TF_VAR_plan_sp_display_name": out["runner_identity_names"]["plan"],
                "TF_VAR_apply_sp_display_name": out["runner_identity_names"]["apply"],
            })
        if self.new_gitlab and out.get("gitlab_vm_name"):
            values.update(GITLAB_VM_RG=out["main_resource_group_name"], GITLAB_VM_NAME=out["gitlab_vm_name"])
        path = WORK / "course.env"
        write_private(path, "".join(f"{k}={v}\n" for k, v in values.items()))
        os.environ["COURSE_ENV"] = str(path)
        return dict(os.environ, **values)

    def step_entra(self):
        s = self.s
        env = self.course_env()
        domain = az_json("rest", "--method", "get", "--url", "https://graph.microsoft.com/v1.0/organization",
                         "--query", "value[0].verifiedDomains[?isDefault].name | [0]")
        rows = [r for r in read_participants(WORK / "participants.csv") if r[0] != "00"]
        entra_csv = WORK / "entra.csv"
        write_private(entra_csv, participants_csv(rows))
        say("  Participants sign in with their own accounts; they are looked up by e-mail address.")
        ids = {nn: oid for nn, _, email in rows if (oid := entra_user(email))}
        ids.update({nn: oid for nn, oid in self.object_ids(entra_csv, domain, env).items() if nn not in ids})
        missing = [r for r in rows if r[0] not in ids]
        if missing:
            say("  No account found in the tenant for: "
                + ", ".join(f"{nn} ({email})" for nn, _, email in missing))
            say("  Check the e-mail addresses (Enter at the next question stops here), or give them an account:")
            how = choose(s, "account_kind", "What now?", [
                ("stop", "Stop; I correct the e-mail addresses (setup.py asks for them again)"),
                ("guests", "Invite them as guests (e-mail invitation; they use their own company account)"),
                ("accounts", f"Create accounts course-<nn>@{domain} with one-time passwords"),
            ], "stop")
            if how == "stop":
                s.unmark("participants")
                raise Stop("correct the e-mail addresses, then run again.")
            if not confirm(f"Create {len(missing)} {'invitations' if how == 'guests' else 'accounts'} now?"):
                raise Stop("no accounts were created.")
            missing_csv = WORK / "missing.csv"
            write_private(missing_csv, participants_csv(missing))
            # Recorded before the run: none of them had an identity, so whatever appears now is ours to remove.
            s.a["entra_created"] = sorted(set(s.a.get("entra_created", [])) | {r[0] for r in missing})
            s.save()
            if how == "guests":
                run(["bash", COURSE_DIR / "entra/invite_guests.sh", missing_csv], env=env)
            else:
                target = HANDOVER / "entra-accounts.txt"
                write_private(target, "")
                with open(target, "a", encoding="utf-8") as handle:
                    run(["bash", COURSE_DIR / "entra/course_accounts.sh", missing_csv, domain], env=env,
                        stdout=handle)
                say(f"  The user names and one-time passwords are in {target.relative_to(ROOT)}.")
                say("  Hand them over separately (user name and password on different channels).")
            missing_csv.unlink()
            for _ in range(6):
                ids.update(self.object_ids(entra_csv, domain, env))
                if all(r[0] in ids for r in rows):
                    break
                time.sleep(10)
            else:
                raise Stop("some new accounts are not visible yet; run again in a minute.")
        s.a["object_ids"] = ids
        s.save()
        say(f"  All {len(rows)} participants have an account.")

    def object_ids(self, entra_csv, domain, env):
        proc = run(["bash", COURSE_DIR / "entra/object_ids.sh", entra_csv, domain], env=env, capture=True,
                   check=False, quiet=True)
        fails = [line for line in proc.stderr.splitlines() if line.startswith("FAIL")]
        if fails:
            raise Stop("\n".join(fails))
        return dict(line.split(" ", 1) for line in proc.stdout.splitlines() if re.fullmatch(r"[0-9]{2} \S+", line))

    def step_course_azure(self):
        s = self.s
        env = self.course_env()
        tfvars = {
            "location": s.a["location"],
            "participants": s.a["numbers"],
            "participant_object_ids": s.a["object_ids"],
            "budget_per_group": s.a["budget_per_group"],
            "budget_contact_emails": s.a["course_budget_emails"],
        }
        var_file = WORK / "course.tfvars.json"
        write_private(var_file, json.dumps(tfvars, indent=2))
        s.a.setdefault("remote_state", {})[COURSE_STACK.name] = True
        s.save()
        self.plan_and_apply(COURSE_STACK, var_file, "the participant resource groups", 3, env=env)
        groups = self.tofu(COURSE_STACK, "output", "-json", "participant_resource_groups", env=env,
                           capture=True, quiet=True).stdout
        write_private(WORK / "groups.json", groups)

    def step_course_gitlab(self):
        s = self.s
        env = self.course_env()
        self.get_token()
        numbers = ",".join(s.a["numbers"])
        participants = WORK / "participants.csv"
        self.once("course:projects", lambda: self.on_gitlab(
            "course-projects", [["projects", "--participants", numbers]],
            ["bash", COURSE_DIR / "gitlab/run_projects.sh", numbers], env))
        self.once("course:labs", lambda: self.push_first_commit(
            f"{COURSE_GROUP}/labs", EXERCISES, "feat: add the course exercises"))
        self.once("course:azure-infra-course", lambda: self.push_first_commit(
            f"{COURSE_GROUP}/azure-infra-course", COURSE_INFRA, "feat: add the course stacks", generate=True))
        self.once("course:protect-main", lambda: self.on_gitlab(
            "course-projects-protect", [["projects", "--participants", numbers, "--protect-main"]],
            ["bash", COURSE_DIR / "gitlab/run_projects.sh", numbers, "--protect-main"], env))
        self.once("course:variable", self.set_course_variable)

        def accounts():
            target = HANDOVER / "gitlab-accounts.txt"
            if s.a.get("gitlab_accounts") == "own":
                self.memberships(add=True)
                return
            if not self.new_gitlab:
                self.on_gitlab("course-accounts", [
                    ["accounts", "--participants-file", participants, "--only", ",".join(batch),
                     "--expires", s.a["expires"]] for batch in batches(s.a["numbers"], ACCOUNT_BATCH)], None, env)
                return
            write_private(target, "")
            for batch in batches(s.a["numbers"], ACCOUNT_BATCH):
                with open(target, "a", encoding="utf-8") as handle:
                    run(["bash", COURSE_DIR / "gitlab/run_accounts.sh", participants, ",".join(batch),
                         "--expires", s.a["expires"]], env=env, stdout=handle)
            say(f"  The GitLab user names and one-time passwords are in {target.relative_to(ROOT)}.")
        self.once("course:accounts", accounts)

    def gitlab_user(self, email):
        users = self.gitlab("GET", f"/users?search={urllib.parse.quote(email)}&without_project_bots=true")
        exact = [u for u in users if email.lower() in {str(u.get(k, "")).lower() for k in ("email", "public_email",
                                                                                            "commit_email")}]
        return exact[0] if len(exact) == 1 else None

    def course_projects(self, nn):
        """Project and access level per participant, as for the course accounts."""
        return [(f"{COURSE_GROUP}/labs", 20), (f"{COURSE_GROUP}/azure-infra-course", 30),
                (f"{COURSE_GROUP}/state-{nn}", 40), (f"{self.s.a['template_group']}/opentofu-pipeline", 20)]

    def memberships(self, add):
        self.get_token()
        rows = read_participants(WORK / "participants.csv")
        users = {nn: self.gitlab_user(email) for nn, _, email in rows}
        missing = [f"{nn} ({email})" for nn, _, email in rows if not users[nn]]
        if missing and add:
            raise Stop("no GitLab account found for: " + ", ".join(missing)
                       + ". Each participant signs in to GitLab once, then run again.")
        ids = {}
        for nn, user in users.items():
            if not user:
                continue
            changed = 0
            for project, level in self.course_projects(nn):
                if project not in ids:
                    found = self.gitlab("GET", f"/projects/{urllib.parse.quote(project, safe='')}", ok=(200, 404))
                    gone = not found.get("id") or marked(found)
                    if gone and add:
                        raise Stop(f"GitLab project {project} is missing; run python3 setup.py to create it again.")
                    ids[project] = None if gone else found["id"]
                if ids[project] is None:
                    continue  # removed together with its group already
                path = f"/projects/{ids[project]}/members"
                member = self.gitlab("GET", f"{path}/{user['id']}", ok=(200, 404))
                if add and member.get("id"):
                    self.gitlab("PUT", f"{path}/{user['id']}", {"access_level": level})
                elif add:
                    self.gitlab("POST", path, {"user_id": user["id"], "access_level": level})
                elif member.get("id"):
                    self.gitlab("DELETE", f"{path}/{user['id']}", ok=(204, 404))
                else:
                    continue
                changed += 1
            if changed:
                say(f"  {user['username']} ({nn}): {'added to' if add else 'removed from'} the course projects")
            else:
                say(f"  {user['username']} ({nn}): no course memberships (left)")

    def on_gitlab(self, name, renders, command, env):
        """Runs a server-side script: by run command on our GitLab VM, or by hand on an existing GitLab."""
        if self.new_gitlab:
            run(command, env=env)
            return
        rubies = []
        with tempfile.TemporaryDirectory() as tmp:
            for index, args in enumerate(renders):
                ruby = Path(tmp) / f"script{index}.rb"
                run([sys.executable, COURSE_DIR / "gitlab/render.py", *args, "--out", ruby], env=env, quiet=True)
                rubies.append(ruby.read_text(encoding="utf-8"))
        target = WORK / "gitlab-server" / f"{name}.sh"
        write_private(target, server_script(*rubies))
        say(f"  This part runs on the GitLab server itself. Copy {target.relative_to(ROOT)} to the")
        say("  GitLab server and run it there as root, then delete it:")
        say(f"    sudo sh {target.name} && rm {target.name}")
        if "accounts" in name:
            say("  It prints the one-time passwords of the course accounts; note them there.")
        if not confirm("Did it run to the end without an error?", default=False):
            raise Stop(f"run {target.name} on the GitLab server, then run this command again.")

    def push_first_commit(self, project_path, source, message, generate=False):
        sys.path.insert(0, str(GITLAB_DIR))
        import gitlab_setup as gs  # noqa: E402
        project = self.gitlab("GET", f"/projects/{urllib.parse.quote(project_path, safe='')}")
        if not project.get("empty_repo"):
            say(f"  {project_path} already has content; left as it is.")
            return
        gl = gs.GitLab(self.gitlab_url(), self.token)
        try:
            user, auth = gs.git_auth(gl)
            author = dict(os.environ, **gs.commit_author(user, {"commit_author": {
                "name": self.s.a.get("commit_name", ""), "email": self.s.a.get("commit_email", "")}}))
        except gs.SetupError as err:
            say(f"  {err}")
            ask(self.s, "commit_name", "Commit author name", user.get("name") or None, p_text)
            ask(self.s, "commit_email", "Commit author e-mail", None, p_email)
            return self.push_first_commit(project_path, source, message, generate)
        url = project["http_url_to_repo"]
        if not url.startswith(self.gitlab_url() + "/"):
            raise Stop(f"{project_path}: the push address {url} does not start with {self.gitlab_url()}.")
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            for rel in gs.source_files(source):
                # The exercises ship sample .tfvars as course material; state, keys and .env never go.
                if gs.FORBIDDEN_FILE.search(rel) and not (source == EXERCISES and rel.endswith(".tfvars")):
                    raise Stop(f"refusing to push {source / rel}")
                (work / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source / rel, work / rel)
            if generate:
                run([sys.executable, COURSE_DIR / "lab5/generate_stacks.py", "--groups", WORK / "groups.json",
                     "--tag", TAG, "--repo", work])
            gs.git(work, "init", "-q", "-b", "main")
            gs.git(work, "add", ".")
            gs.git(work, "commit", "-q", "-m", message, env=author)
            gs.git(work, "push", "-q", url, "main", env=auth)
        say(f"  {project_path}: first commit pushed.")

    def set_course_variable(self):
        project = urllib.parse.quote(f"{COURSE_GROUP}/azure-infra-course", safe="")
        body = {"key": "TF_VAR_subscription_id", "value": self.s.a["subscription_id"], "masked": True,
                "protected": False, "raw": True, "variable_type": "env_var"}
        status = self.gitlab("GET", f"/projects/{project}/variables/TF_VAR_subscription_id", ok=(200, 404))
        if isinstance(status, dict) and status.get("key"):
            self.gitlab("PUT", f"/projects/{project}/variables/TF_VAR_subscription_id", body)
        else:
            self.gitlab("POST", f"/projects/{project}/variables", body)
        say("  azure-infra-course: CI/CD variable TF_VAR_subscription_id set.")

    def step_course_runners(self):
        env = self.course_env()
        self.vms_running()
        say("  Parallel jobs: 4 on the plan runner (for the merge request plans), 2 on the apply runner.")
        run(["bash", COURSE_DIR / "runners/set_concurrent.sh"], env=env)
        if self.new_gitlab:
            run(["bash", COURSE_DIR / "runners/check_course_runners.sh"], env=env)

    # ----- removal

    def remove_accounts(self, gitlab_going):
        s = self.s
        participants = WORK / "participants.csv"
        if not participants.exists():
            say("  No participants were set up; nothing to remove.")
            return
        if gitlab_going:
            say("  GitLab accounts: go with the GitLab server.")
        elif s.a.get("gitlab_accounts") == "own":
            say("  GitLab: the participants' own accounts stay; only their course memberships are removed.")
            self.memberships(add=False)
        elif self.new_gitlab:
            self.vms_running()
            run(["bash", COURSE_DIR / "gitlab/run_remove_accounts.sh", participants], env=self.course_env())
        else:
            self.on_gitlab("course-remove-accounts", [["remove-accounts", "--participants-file", participants]],
                           None, self.course_env())
        created = s.a.get("entra_created", [])
        if created:
            domain = az_json("rest", "--method", "get", "--url", "https://graph.microsoft.com/v1.0/organization",
                             "--query", "value[0].verifiedDomains[?isDefault].name | [0]")
            remove_csv = WORK / "remove.csv"
            write_private(remove_csv, participants_csv(
                [r for r in read_participants(participants) if r[0] in created]))
            say("  Entra ID: only the identities this setup created are removed.")
            run(["bash", COURSE_DIR / "entra/remove_identities.sh", remove_csv, domain], env=self.course_env())
            remove_csv.unlink()
            s.a["entra_created"] = []
        else:
            say("  Entra ID: this setup created no identities; existing guests and accounts stay.")
        s.unmark("entra", "course:accounts", "course_gitlab", "course_runners")

    def delete(self, kind, path):
        """Deletes a group or project; kind is 'groups' or 'projects'."""
        found = self.gitlab("GET", f"/{kind}/{urllib.parse.quote(path, safe='')}", ok=(200, 404))
        if not found.get("id"):
            say(f"  {path}: not there")
            return
        # By ID from here on: with delayed deletion, GitLab renames what it has marked for deletion.
        item = f"/{kind}/{found['id']}"
        if not marked(found):
            self.gitlab("DELETE", item, ok=(200, 202, 204))
        say(f"  {path}: GitLab deletes it in the background; waiting (up to 10 minutes)...")
        removed_for_good = False
        for _ in range(120):
            found = self.gitlab("GET", item, ok=(200, 404))
            if not found.get("id"):
                say(f"  {path}: deleted")
                return
            if marked(found):
                if kind == "groups" and not found.get("parent_id"):
                    # GitLab keeps a top-level group until its deletion waiting period has passed and
                    # offers no way to shorten that; the name is free again already.
                    say(f"  {path}: marked for deletion as {found['full_path']}; GitLab removes it after "
                        "its deletion waiting period.")
                    return
                if not removed_for_good:
                    # Delayed deletion: projects and subgroups can be deleted for good right away.
                    current = found.get("full_path") or found.get("path_with_namespace")
                    self.gitlab("DELETE", f"{item}?permanently_remove=true&full_path="
                                f"{urllib.parse.quote(current, safe='')}", ok=(200, 202, 204))
                    removed_for_good = True
            time.sleep(5)
        raise Stop(f"{path} still exists after 10 minutes; check it in GitLab, then run remove again.")

    def remove_projects(self, gitlab_going):
        if gitlab_going:
            say("  Course projects: go with the GitLab server.")
        else:
            self.get_token()
            for group in (COURSE_GROUP, COURSE_INTERNAL_GROUP):
                self.delete("groups", group)
        self.s.unmark("course:", "course_gitlab", "course_runners")

    def remove_groups(self, gitlab_going):
        if not self.has_resources(COURSE_STACK):
            say("  No participant resource groups; nothing to remove.")
            return
        self.plan_and_apply(COURSE_STACK, WORK / "course.tfvars.json",
                            "the participant resource groups with everything in them", 5, env=self.course_env(),
                            destroy=True, extra=["-var", "allow_destroy_with_contents=true"])
        self.s.unmark("course_azure", "course_gitlab", "course_runners")

    def remove_templates(self, gitlab_going):
        s = self.s
        if gitlab_going:
            say("  Template projects and runners: go with the GitLab server.")
        else:
            self.get_token()
            group = s.a.get("template_group", "iac-template")
            for project in ("opentofu-pipeline", "azure-infra"):
                quoted = urllib.parse.quote(f"{group}/{project}", safe="")
                runners = self.gitlab("GET", f"/projects/{quoted}/runners?type=project_type", ok=(200, 404))
                for runner in runners if isinstance(runners, list) else []:
                    self.gitlab("DELETE", f"/runners/{runner['id']}", ok=(204, 404))
                    say(f"  runner {runner.get('description')}: deleted in GitLab")
                # The group stays: its state projects are removed last, with the Azure resources.
                self.delete("projects", f"{group}/{project}")
            if self.has_resources(AZURE_STACK):
                self.vms_running()
                out = self.outputs()
                for role, vm in out["runner_vm_names"].items():
                    run(["az", "vm", "run-command", "invoke", "-g", out["main_resource_group_name"], "-n", vm,
                         "--command-id", "RunShellScript", "--scripts", "gitlab-runner unregister --all-runners",
                         "--query", "value[0].message", "-o", "tsv"], capture=True, check=False)
                    say(f"  {role} runner VM: runners unregistered")
        s.unmark("templates", "templates:", "course_gitlab", "course_runners")

    def remove_azure(self, gitlab_going):
        s = self.s
        if self.has_resources(COURSE_STACK):
            raise Stop("the participant resource groups still exist; remove them first (they use the runner identities).")
        if not self.has_resources(AZURE_STACK):
            say("  No Azure resources from this setup; nothing to remove.")
        else:
            what = ("the GitLab server with all its data, the runner VMs, network and identities" if self.new_gitlab
                    else "the runner VMs, network and identities")
            if self.remote(AZURE_STACK):
                # The state comes back first: with a new GitLab, the server holding it is deleted too.
                self.migrate(AZURE_STACK, to_gitlab=False)
            if self.token_ours:
                self.revoke_token()
            self.plan_and_apply(AZURE_STACK, WORK / "azure.tfvars.json", what, 10, destroy=True)
            for name in ("terraform.tfstate", "terraform.tfstate.backup"):
                (AZURE_STACK / name).unlink(missing_ok=True)
        # From here on all state is local (the course stack is empty, see above); record that before the
        # state projects go, so a stopped run does not look for state in projects that no longer exist.
        s.a["remote_state"] = {}
        s.save()
        for stack in (AZURE_STACK, COURSE_STACK):
            (stack / "backend.tf").unlink(missing_ok=True)
        if not gitlab_going and s.a.get("state_project_ids"):
            self.get_token()
            group = s.a.get("template_group", "iac-template")
            for project in STATE_PROJECTS.values():
                self.delete("projects", f"{group}/{project}")
            remaining = self.gitlab("GET", f"/groups/{urllib.parse.quote(group, safe='')}/projects", ok=(200, 404))
            if isinstance(remaining, list) and not remaining:
                self.delete("groups", group)
        s.a.pop("state_project_ids", None)
        s.a.pop("remote_state", None)
        s.a.pop("outputs", None)
        s.save()
        s.unmark("azure_apply", "gitlab_ready", "templates", "templates:", "state", "course:", "course_azure",
                 "course_gitlab", "course_runners")

    def summary(self):
        s = self.s
        say()
        say("Done")
        say("----")
        say(f"  GitLab: {self.gitlab_url()}")
        say(f"  Template projects: {s.a.get('template_group')}/opentofu-pipeline and azure-infra")
        if "course_runners" in s.done:
            say(f"  Course projects: {COURSE_GROUP}/labs and {COURSE_GROUP}/azure-infra-course")
        if HANDOVER.exists() and any(HANDOVER.iterdir()):
            say(f"  Passwords to hand over: {HANDOVER.relative_to(ROOT)}/ (delete the files once handed over)")
        if self.new_gitlab:
            out = self.outputs()
            say("  Sign in to GitLab as root. The initial password is on the GitLab VM for 24 hours after")
            say("  the install; afterwards reset it with: sudo gitlab-rake \"gitlab:password:reset[root]\"")
            if confirm("Show the initial root password now?", default=False):
                proc = run(["az", "vm", "run-command", "invoke", "-g", out["main_resource_group_name"],
                            "-n", out["gitlab_vm_name"], "--command-id", "RunShellScript", "--scripts",
                            "grep '^Password:' /etc/gitlab/initial_root_password || echo 'file already removed'",
                            "--query", "value[0].message", "-o", "tsv"], capture=True, check=False, quiet=True)
                say("  " + "\n  ".join(line for line in proc.stdout.splitlines() if "Password" in line or "removed" in line))
                say("  Change it after the first sign-in.")
        if s.a.get("state_project_ids"):
            group = s.a["template_group"]
            say(f"  OpenTofu state: GitLab projects {group}/{STATE_PROJECTS['azure']} and "
                f"{group}/{STATE_PROJECTS['course-setup']}")


STEPS = [
    ("tools", "Tools", Wizard.step_tools),
    ("azure", "Azure sign-in and subscription", Wizard.step_azure),
    ("settings", "Settings", Wizard.step_settings),
    ("azure_apply", "Create the Azure resources", Wizard.step_azure_apply),
    ("gitlab_ready", "GitLab reachable", Wizard.step_gitlab_ready),
    ("templates", "GitLab template projects and runners", Wizard.step_templates),
    ("state", "OpenTofu state into GitLab", Wizard.step_state),
    ("course_choice", "Course environment", Wizard.step_course_choice),
    ("participants", "Participants", Wizard.step_participants),
    ("entra", "Participant accounts in Entra ID", Wizard.step_entra),
    ("course_azure", "Participant resource groups", Wizard.step_course_azure),
    ("course_gitlab", "GitLab course projects and accounts", Wizard.step_course_gitlab),
    ("course_runners", "Runners for the course", Wizard.step_course_runners),
]
# Parts of `setup.py remove`, in the order they run.
PARTS = [
    ("accounts", "Course accounts or memberships in GitLab, and identities this setup created in Entra ID",
     Wizard.remove_accounts),
    ("projects", f"Course projects in GitLab (groups {COURSE_GROUP} and {COURSE_INTERNAL_GROUP})", Wizard.remove_projects),
    ("groups", "Participant resource groups in Azure, with everything in them", Wizard.remove_groups),
    ("templates", "Template projects and runners in GitLab", Wizard.remove_templates),
    ("azure", "Azure resources: runner VMs, network, identities, budgets, and the GitLab server if the setup "
              "created it", Wizard.remove_azure),
]
# Steps that only read or ask run again on every start, so a new sign-in or a changed answer counts.
ALWAYS = {"tools", "azure"}


# ---------------------------------------------------------------- helpers without state

def entra_user(email):
    """Object ID of the one user whose e-mail or sign-in name is this address, else None."""
    quoted = email.replace("'", "''")
    users = az_json("rest", "--method", "get", "--url", "https://graph.microsoft.com/v1.0/users",
                    "--url-parameters", f"$filter=mail eq '{quoted}' or userPrincipalName eq '{quoted}'",
                    "$select=id", "--query", "value[].id", check=False)
    return users[0] if users and len(users) == 1 else None


def public_ip():
    try:
        with urllib.request.urlopen("https://api.ipify.org", timeout=10) as resp:
            return resp.read().decode().strip() + "/32"
    except (OSError, urllib.error.URLError):
        return None


def reachable(url):
    try:
        with urllib.request.urlopen(url, timeout=15) as resp:
            return resp.status < 500
    except urllib.error.HTTPError as err:
        return err.code < 500
    except (OSError, urllib.error.URLError):
        return False


def wait_for(url, minutes):
    start = time.monotonic()
    while time.monotonic() - start < minutes * 60:
        if reachable(url):
            return True
        waited = int((time.monotonic() - start) / 60)
        say(f"  ... still waiting ({waited} min)")
        time.sleep(60)
    return False


def parse_parts(raw):
    """'1,3' or '6' (everything) -> part keys in run order."""
    numbers = {int(n) for n in re.findall(r"[0-9]+", raw)}
    if not numbers or not numbers <= set(range(1, len(PARTS) + 2)):
        raise ValueError(f"numbers from 1 to {len(PARTS) + 1}")
    if len(PARTS) + 1 in numbers:
        return [key for key, _, _ in PARTS]
    return [PARTS[n - 1][0] for n in sorted(numbers)]


def remove():
    os.umask(0o077)
    state = State(WORK / "state.json")
    if not state.a.get("subscription_id"):
        say("Nothing was set up from this folder.")
        return 0
    os.environ.setdefault("AZURE_CONFIG_DIR", str(Path.home() / ".azure"))
    wizard = Wizard(state)
    try:
        run(["az", "account", "set", "--subscription", state.a["subscription_id"]], quiet=True)
        say("What do you want to remove?")
        for number, (_, label, _) in enumerate(PARTS, 1):
            say(f"  {number}) {label}")
        say(f"  {len(PARTS) + 1}) Everything")
        while True:
            try:
                chosen = parse_parts(read_line("  Numbers, comma-separated: "))
                break
            except ValueError as err:
                say(f"    Expected {err}")
        # With a new GitLab, its content goes with the server: now, or it already went.
        gitlab_going = wizard.new_gitlab and ("azure" in chosen or not wizard.has_resources(AZURE_STACK))
        say()
        say("This removes:")
        for key, label, _ in PARTS:
            if key in chosen:
                say(f"  - {label}")
        if gitlab_going:
            say("  GitLab content goes with the GitLab server (or already went), so it is not removed one by one.")
        if not confirm("Go ahead? Each part shows what it deletes and asks again.", default=False):
            return 0
        for key, label, func in PARTS:
            if key in chosen:
                say()
                say(f"Remove: {label}")
                func(wizard, gitlab_going)
        say()
        say("Removed. Run python3 setup.py to set it up again; your answers are kept as defaults.")
        return 0
    except Stop as err:
        say()
        say(f"Stopped: {err}")
        return 1
    except KeyboardInterrupt:
        say()
        say("Stopped.")
        return 130
    finally:
        wizard.revoke_token()


def interrupted(signum, frame):
    raise KeyboardInterrupt  # a kill ends like Ctrl+C, so the GitLab token is still revoked


def main():
    signal.signal(signal.SIGTERM, interrupted)
    if sys.argv[1:] == ["remove"]:
        return remove()
    if sys.argv[1:]:
        say("usage: python3 setup.py          set up, or continue after a stop\n"
            "       python3 setup.py remove   remove parts or everything")
        return 2
    os.umask(0o077)
    state = State(WORK / "state.json")
    names = [name for name, _, _ in STEPS]
    if state.done:
        if all(n in state.done for n in names):
            say("The setup ran to the end before.")
            if not confirm("Run all steps again, with your answers as defaults?", default=False):
                return 0
            state.done = []
        elif not confirm("Continue where the last run stopped?"):
            state.done = []
        state.save()
    os.environ.setdefault("AZURE_CONFIG_DIR", str(Path.home() / ".azure"))
    wizard = Wizard(state)
    try:
        for number, (name, title, func) in enumerate(STEPS, 1):
            if name in state.done and name not in ALWAYS:
                continue
            heading(number, len(STEPS), title)
            func(wizard)
            state.mark(name)
        wizard.summary()
        return 0
    except Finish as end:
        say()
        say(str(end))
        wizard.summary()
        return 0
    except Stop as err:
        say()
        say(f"Stopped: {err}")
        say("Run python3 setup.py again to continue from here.")
        return 1
    except KeyboardInterrupt:
        say()
        say("Stopped. Run python3 setup.py again to continue from here.")
        return 130
    finally:
        wizard.revoke_token()


if __name__ == "__main__":
    sys.exit(main())
