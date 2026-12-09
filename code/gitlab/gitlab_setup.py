#!/usr/bin/env python3
"""Sets up the GitLab projects and runners from config.toml. The token comes from GITLAB_TOKEN."""
import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
STACK = HERE.parent / "azure"
VM_SCRIPT = HERE / "register-runner.sh"
CERT_SCRIPT = HERE / "make-certificate.sh"
SOURCES = {"pipeline": HERE.parent / "opentofu-pipeline", "infra": HERE.parent / "azure-infra"}
PROJECTS = {"pipeline": "opentofu-pipeline", "infra": "azure-infra"}
TAG = "v1.0.0"
COMMIT_MESSAGES = {"pipeline": f"feat: add pipeline component {TAG}", "infra": "feat: add azure-infra"}

FORBIDDEN_FILE = re.compile(r"(^|/)(\.env(\.[^/]*)?|\.terraformrc|terraform\.rc|(id_rsa|id_ed25519|credentials)[^/]*"
                            r"|plan\.(txt|json)|plan-report\.json|[^/]*\.(pem|key|pfx|p12|tfvars|tfvars\.json|tfstate|tfplan)"
                            r"|[^/]*\.tfstate\.[^/]*)$")

# Baseline of both projects (runbook section 4), deliberately not configurable.
SETTINGS = {
    "visibility": "private",
    "public_jobs": False,
    "shared_runners_enabled": False,
    "group_runners_enabled": False,
    "keep_latest_artifact": False,
    "protect_merge_request_pipelines": False,
    "ci_pipeline_variables_minimum_override_role": "no_one_allowed",
    "only_allow_merge_if_pipeline_succeeds": True,
    "only_allow_merge_if_all_discussions_are_resolved": True,
    "allow_merge_on_skipped_pipeline": False,
}
NO_ONE, MAINTAINER = 0, 40
LEVEL_NAMES = {NO_ONE: "no one", MAINTAINER: "Maintainers"}
PROTECTED_TAGS = {"pipeline": {"v*": MAINTAINER}, "infra": {}}
VARIABLES = {  # azure-infra only; the values come from the parameters
    "TF_VAR_subscription_id": {"param": "subscription_id", "masked": True},
    "TF_VAR_resource_group_name": {"param": "resource_group", "masked": False},
}
RUNNERS = {  # azure: signs in to Azure with the identity of the same name
    "plan": {"project": "infra", "tag": "protected-branch-false", "access_level": "not_protected", "azure": True},
    "apply": {"project": "infra", "tag": "protected-branch-true", "access_level": "ref_protected", "azure": True},
    "ci": {"project": "pipeline", "tag": "ci-lint", "access_level": "not_protected", "azure": False},
}

CONFIG_KEYS = {"gitlab_url", "group", "tenant_id", "subscription_id", "resource_group",
               "runner_resource_group", "runner_identity", "runner_vms", "commit_author_name", "commit_author_email"}
IDENTITY_OUTPUTS = {"managed": "runner_identity_client_ids", "certificate": "runner_sp_client_ids"}
GUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
GROUP_PATH = re.compile(r"[a-z0-9][a-z0-9_.-]{0,62}")
AUTHOR_NAME = re.compile(r"[^<>\n]{1,100}")
AUTHOR_EMAIL = re.compile(r"[^<>\s@]{1,64}@[^<>\s@]{1,190}")
PEM = re.compile(r"-----BEGIN CERTIFICATE-----\n([A-Za-z0-9+/=\n]+?)\n-----END CERTIFICATE-----")


class SetupError(Exception):
    pass


def fail(message):
    raise SetupError(message)


# ---------------------------------------------------------------- parameters

def load_config(path):
    try:
        with open(path, "rb") as handle:
            cfg = tomllib.load(handle)
    except FileNotFoundError:
        fail(f"{path} not found. Copy config.example.toml to config.toml first.")
    unknown = set(cfg) - CONFIG_KEYS
    if unknown:
        fail(f"unknown config keys: {sorted(unknown)}")
    if not GROUP_PATH.fullmatch(cfg.get("group", "")):
        fail("group: one path segment of lower-case letters, digits, '.', '-' and '_'")
    if cfg.get("runner_identity", "managed") not in IDENTITY_OUTPUTS:
        fail("runner_identity: managed or certificate")
    for key, pattern in (("commit_author_name", AUTHOR_NAME), ("commit_author_email", AUTHOR_EMAIL)):
        if cfg.get(key) and not pattern.fullmatch(cfg[key]):
            fail(f"{key}: not usable as a git author")
    unknown_vms = set(cfg.get("runner_vms", {})) - set(RUNNERS)
    if unknown_vms:
        fail(f"runner_vms: unknown keys {sorted(unknown_vms)}")
    return cfg


def terraform_outputs():
    binary = shutil.which("tofu") or shutil.which("terraform") or fail("neither tofu nor terraform found")
    proc = subprocess.run([binary, "output", "-json"], cwd=STACK, capture_output=True, text=True)
    if proc.returncode != 0:
        fail(f"{Path(binary).name} output failed in {STACK}: {proc.stderr.strip()[:300]}")
    return {key: value["value"] for key, value in json.loads(proc.stdout).items()}


def az_account():
    proc = subprocess.run(["az", "account", "show", "--output", "json"], capture_output=True, text=True)
    if proc.returncode != 0:
        fail(f"az account show failed: {proc.stderr.strip()[:300]}")
    account = json.loads(proc.stdout)
    return {"tenant_id": account["tenantId"], "subscription_id": account["id"]}


def resolve(cfg, outputs, account, identities=True):
    """Config values; empty ones come from the terraform outputs and az, called only when needed."""
    cache = {}

    def out(name, key=None):
        if "outputs" not in cache:
            cache["outputs"] = outputs()
        value = cache["outputs"].get(name)
        if key is not None:
            value = (value or {}).get(key)
        if not value:
            fail(f"code/azure has no output {name}" + (f"[{key}]" if key else ""))
        return value

    def acc(name):
        if "account" not in cache:
            cache["account"] = account()
        return cache["account"][name]

    identity = cfg.get("runner_identity", "managed")
    vms = dict(cfg.get("runner_vms", {}))
    for key in ("plan", "apply"):
        vms[key] = vms.get(key) or out("runner_vm_names", key)
    vms["ci"] = vms.get("ci") or vms["plan"]
    apply_vm = out("runner_vm_names", "apply")
    for key in ("plan", "ci"):
        if vms[key] == apply_vm:
            fail(f"{key} must not run on {apply_vm}: every job there can get the apply identity")
    params = {
        "gitlab_url": (cfg.get("gitlab_url") or out("gitlab_url")).rstrip("/"),
        "group": cfg["group"],
        "tenant_id": cfg.get("tenant_id") or acc("tenant_id"),
        "subscription_id": cfg.get("subscription_id") or acc("subscription_id"),
        "resource_group": cfg.get("resource_group") or out("lab_resource_group_name"),
        "runner_resource_group": cfg.get("runner_resource_group") or out("main_resource_group_name"),
        "runner_identity": identity,
        "runner_vms": vms,
        "commit_author": {"name": cfg.get("commit_author_name", ""), "email": cfg.get("commit_author_email", "")},
    }
    if not params["gitlab_url"].startswith("https://"):
        fail("gitlab_url must start with https://")
    for key in ("tenant_id", "subscription_id"):
        if not GUID.fullmatch(params[key].lower()):
            fail(f"{key} is not a GUID")
    if not identities:
        return params
    params["client_ids"] = {key: out(IDENTITY_OUTPUTS[identity], key) for key in ("plan", "apply")}
    for key, client_id in params["client_ids"].items():
        if not GUID.fullmatch(client_id.lower()):
            fail(f"the client ID of the {key} identity is not a GUID")
    if params["client_ids"]["plan"].lower() == params["client_ids"]["apply"].lower():
        fail("plan and apply have the same client ID")
    return params


# ---------------------------------------------------------------- GitLab API

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # the token must not follow a redirect to another address


OPENER = urllib.request.build_opener(_NoRedirect)


class GitLab:
    def __init__(self, url, token):
        self.api = url + "/api/v4"
        self.token = token

    def request(self, method, path, data=None):
        body = None if data is None else json.dumps(data).encode()
        req = urllib.request.Request(self.api + path, data=body, method=method,
                                     headers={"PRIVATE-TOKEN": self.token, "Content-Type": "application/json"})
        try:
            with OPENER.open(req, timeout=60) as resp:
                raw = resp.read()
                return resp.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as err:
            raw = err.read()
            try:
                return err.code, json.loads(raw)
            except ValueError:
                return err.code, raw.decode(errors="replace")[:300]
        except urllib.error.URLError as err:
            fail(f"{method} {path}: {err.reason}")


def q(path):
    return urllib.parse.quote(path, safe="")


def call(gl, method, path, data=None, what=""):
    status, payload = gl.request(method, path, data)
    if status not in (200, 201, 204):
        fail(f"{what or method + ' ' + path}: HTTP {status} {payload}")
    return payload


def find(gl, path):
    status, payload = gl.request("GET", path)
    if status == 404:
        return None
    if status != 200:
        fail(f"GET {path}: HTTP {status} {payload}")
    return payload


def get_project(gl, group, key):
    return find(gl, f"/projects/{q(group + '/' + PROJECTS[key])}")


def ensure_group(gl, group):
    found = find(gl, f"/groups/{q(group)}")
    if found:
        return found
    created = call(gl, "POST", "/groups", {"name": group, "path": group, "visibility": "private"},
                   what=f"create group {group}")
    print(f"group {group}: created")
    return created


def ensure_project(gl, group_obj, key):
    found = get_project(gl, group_obj["full_path"], key)
    if found:
        return found
    name = PROJECTS[key]
    created = call(gl, "POST", "/projects",
                   {"name": name, "path": name, "namespace_id": group_obj["id"], "visibility": "private",
                    "initialize_with_readme": False}, what=f"create project {name}")
    print(f"project {name}: created")
    return created


def apply_settings(gl, key, project):
    updated = call(gl, "PUT", f"/projects/{project['id']}", SETTINGS, what=f"settings of {PROJECTS[key]}")
    # GitLab ignores attributes it does not know, so compare what it returns.
    diff = {k: updated.get(k) for k, v in SETTINGS.items() if updated.get(k) != v}
    if diff:
        fail(f"{PROJECTS[key]}: settings not applied: {diff}")
    print(f"project {PROJECTS[key]}: settings ok")


def levels(entries):
    """Role-based access levels; entries for single users or groups count as a difference."""
    return sorted(e["access_level"] if not (e.get("user_id") or e.get("group_id") or e.get("deploy_key_id")) else -1
                  for e in entries)


def main_protection_ok(branch, push, force_push=False):
    return (levels(branch["push_access_levels"]) == [push]
            and levels(branch["merge_access_levels"]) == [MAINTAINER]
            and bool(branch.get("allow_force_push")) == force_push)


def protect_main(gl, key, project, push, force_push=False):
    pid = project["id"]
    branches = call(gl, "GET", f"/projects/{pid}/protected_branches?per_page=100")
    others = sorted(b["name"] for b in branches if b["name"] != "main")
    if others:
        fail(f"{PROJECTS[key]}: unexpected protected branches {others}. Remove them in GitLab first.")
    main = next((b for b in branches if b["name"] == "main"), None)
    if not (main and main_protection_ok(main, push, force_push)):
        if main:
            call(gl, "DELETE", f"/projects/{pid}/protected_branches/main", what="unprotect main")
        call(gl, "POST", f"/projects/{pid}/protected_branches",
             {"name": "main", "push_access_level": push, "merge_access_level": MAINTAINER,
              "unprotect_access_level": MAINTAINER, "allow_force_push": force_push}, what="protect main")
    print(f"project {PROJECTS[key]}: main protected (push {LEVEL_NAMES[push]}, merge Maintainers"
          + (", force push allowed)" if force_push else ")"))


def protect_tags(gl, key, project):
    pid = project["id"]
    wanted = PROTECTED_TAGS[key]
    current = {t["name"]: levels(t["create_access_levels"])
               for t in call(gl, "GET", f"/projects/{pid}/protected_tags?per_page=100")}
    extra = sorted(set(current) - set(wanted))
    if extra:
        fail(f"{PROJECTS[key]}: unexpected protected tags {extra}. Remove them in GitLab first.")
    for name, level in wanted.items():
        if current.get(name) == [level]:
            continue
        if name in current:
            call(gl, "DELETE", f"/projects/{pid}/protected_tags/{q(name)}", what=f"unprotect tag {name}")
        call(gl, "POST", f"/projects/{pid}/protected_tags", {"name": name, "create_access_level": level},
             what=f"protect tag {name}")
    print(f"project {PROJECTS[key]}: protected tags {', '.join(wanted) or 'none'}")


def set_variables(gl, project, params):
    pid = project["id"]
    current = {v["key"] for v in call(gl, "GET", f"/projects/{pid}/variables?per_page=100")}
    extra = sorted(current - set(VARIABLES))
    if extra:
        fail(f"azure-infra: unexpected CI/CD variables {extra}. Azure credentials never go into variables.")
    for name, spec in VARIABLES.items():
        body = {"key": name, "value": params[spec["param"]], "masked": spec["masked"], "protected": False,
                "raw": True, "variable_type": "env_var"}
        if name in current:
            call(gl, "PUT", f"/projects/{pid}/variables/{name}", body, what=f"update {name}")
        else:
            call(gl, "POST", f"/projects/{pid}/variables", body, what=f"create {name}")
    print(f"project azure-infra: variables {', '.join(VARIABLES)}")


# ---------------------------------------------------------------- first commits

# Local working files that never belong in a project; secrets are refused separately (FORBIDDEN_FILE).
SKIP_DIRS = {".git", ".terraform", ".setup", "__pycache__", ".idea", ".vscode"}
SKIP_FILES = re.compile(r"(^|/)(\.DS_Store|crash(\.[^/]*)?\.log|[^/]*\.pyc)$")


def source_files(src):
    """Files of the source folder to push, without local working files; works without git."""
    files = []
    for path in sorted(src.rglob("*")):
        rel = path.relative_to(src).as_posix()
        if any(part in SKIP_DIRS for part in path.relative_to(src).parts) or SKIP_FILES.search(rel):
            continue
        if path.is_file() or path.is_symlink():
            files.append(rel)
    return files


def export_tree(key, src, dest, group):
    """Copy the files of one project into dest, ready for its single first commit."""
    files = source_files(src)
    bad = [f for f in files if FORBIDDEN_FILE.search(f) or (src / f).is_symlink()]
    if bad:
        fail(f"{PROJECTS[key]}: refusing to export {bad}")
    for rel in files:
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / rel, target)
    if key == "infra":
        ci = dest / ".gitlab-ci.yml"
        text = ci.read_text(encoding="utf-8")
        include = f"/<group>/opentofu-pipeline/validate-plan-apply@{TAG}"
        if text.count(include) != 1 or text.count("<group>") != 1:
            fail(f"azure-infra/.gitlab-ci.yml must hold the include .../<group>/...@{TAG} once")
        ci.write_text(text.replace("<group>", group), encoding="utf-8")
    return files


def git(cwd, *args, env=None):
    proc = subprocess.run(["git", "-c", "core.hooksPath=/dev/null", *args], cwd=cwd, capture_output=True,
                          text=True, env=env)
    if proc.returncode != 0:
        fail(f"git {args[0]} failed: {proc.stderr.strip()[:300]}")
    return proc.stdout


def repo_url(key, project, params):
    url = project["http_url_to_repo"]
    if not url.startswith(params["gitlab_url"] + "/"):
        fail(f"{PROJECTS[key]}: the push address does not start with gitlab_url. Check external_url in GitLab.")
    return url


def git_auth(gl):
    """The token owner, and an environment that hands git the token in a header, never in a URL or argument."""
    user = call(gl, "GET", "/user", what="token owner")
    auth = base64.b64encode(f"{user['username']}:{gl.token}".encode()).decode()
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_CONFIG_COUNT="2",
               GIT_CONFIG_KEY_0="http.extraHeader", GIT_CONFIG_VALUE_0=f"Authorization: Basic {auth}",
               GIT_CONFIG_KEY_1="http.followRedirects", GIT_CONFIG_VALUE_1="false")
    return user, env


def commit_author(user, params):
    """Author and committer: config.toml, else the token owner's name and public email, else its commit email."""
    name = params["commit_author"]["name"] or user.get("name") or ""
    email = params["commit_author"]["email"] or user.get("public_email") or user.get("commit_email") or ""
    if not AUTHOR_NAME.fullmatch(name):
        fail("no usable commit author name: set commit_author_name in config.toml")
    if not AUTHOR_EMAIL.fullmatch(email):
        fail(f"no usable commit author email: give {user.get('username')} a public email in GitLab "
             "or set commit_author_email in config.toml")
    return {"GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email,
            "GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": email}


def push_first_commit(gl, key, project, params):
    url = repo_url(key, project, params)
    user, auth = git_auth(gl)
    author = dict(os.environ, **commit_author(user, params))
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        export_tree(key, SOURCES[key], work, params["group"])
        git(work, "init", "-q", "-b", "main")
        git(work, "add", ".")
        git(work, "commit", "-q", "-m", COMMIT_MESSAGES[key], env=author)
        refs = ["main"]
        if key == "pipeline":
            git(work, "tag", "-a", TAG, "-m", TAG, env=author)
            refs.append(TAG)
        git(work, "push", "--atomic", "-q", url, *refs, env=auth)
    print(f"project {PROJECTS[key]}: first commit pushed" + (f" with tag {TAG}" if key == "pipeline" else ""))


def wait_for_pipeline(gl, key, project, timeout=180, sleep=time.sleep):
    for _ in range(timeout // 5):
        if call(gl, "GET", f"/projects/{project['id']}/pipelines?ref=main&per_page=1"):
            return
        sleep(5)
    fail(f"{PROJECTS[key]}: no pipeline for main after {timeout} s. Check the project, then run apply again.")


def apply(gl, params):
    group = ensure_group(gl, params["group"])
    projects = {key: ensure_project(gl, group, key) for key in PROJECTS}
    set_variables(gl, projects["infra"], params)
    for key, project in projects.items():
        apply_settings(gl, key, project)
        protect_tags(gl, key, project)
        if call(gl, "GET", f"/projects/{project['id']}")["empty_repo"]:
            # Protect main before the first push, so the first pipeline already runs as protected.
            protect_main(gl, key, project, push=MAINTAINER)
            push_first_commit(gl, key, project, params)
            wait_for_pipeline(gl, key, project)  # its protected flag is set now
        else:
            print(f"project {PROJECTS[key]}: repository not empty, push skipped")
        protect_main(gl, key, project, push=NO_ONE)
        if key == "pipeline" and not find(gl, f"/projects/{project['id']}/repository/tags/{q(TAG)}"):
            fail(f"opentofu-pipeline has no tag {TAG}")
    print("apply done. Next: python3 gitlab_setup.py runner plan, then apply, then ci.")


# ---------------------------------------------------------------- reauthor

def force_push_main(gl, key, project, push):
    """Allows force push on main just for one push; the baseline comes back even when something fails."""
    try:
        protect_main(gl, key, project, push=MAINTAINER, force_push=True)
        push()
    finally:
        try:
            protect_main(gl, key, project, push=NO_ONE)
        except SetupError as err:
            fail(f"{PROJECTS[key]}: main is NOT protected as it should be ({err}). Run apply to restore it.")


def retag(gl, project, work, url, commit, author, auth, exists):
    """Points tag v1.0.0 at the commit, tagged by the commit author."""
    message = TAG
    if exists:
        git(work, "fetch", "-q", "--no-tags", url, f"+refs/tags/{TAG}:refs/tags/{TAG}", env=auth)
        header, _, body = git(work, "cat-file", "tag", f"refs/tags/{TAG}").partition("\n\n")
        tagger = re.search(r"^tagger (.*) <(.*)> \d+ [+-]\d{4}$", header, re.M)
        peeled = git(work, "rev-parse", f"refs/tags/{TAG}^{{commit}}").strip()
        identity = (author["GIT_COMMITTER_NAME"], author["GIT_COMMITTER_EMAIL"])
        if peeled == commit and tagger and tagger.groups() == identity:
            print(f"project opentofu-pipeline: tag {TAG} already right, unchanged")
            return
        message = body.strip() or TAG
        # Nobody may move a protected tag by push, so it is deleted and pushed again.
        call(gl, "DELETE", f"/projects/{project['id']}/repository/tags/{q(TAG)}", what=f"delete tag {TAG}")
    git(work, "tag", "-f", "-a", TAG, "-m", message, commit, env=dict(os.environ, **author))
    try:
        git(work, "push", "-q", url, f"refs/tags/{TAG}:refs/tags/{TAG}", env=auth)
    except SetupError as err:
        fail(f"opentofu-pipeline: tag {TAG} is missing now ({err}). Run reauthor again.")
    print(f"project opentofu-pipeline: tag {TAG} created again on the rebuilt commit")


def reauthor(gl, params):
    """Rebuilds the single commit of both projects, and tag v1.0.0, with the commit author; same tree and message."""
    user, auth = git_auth(gl)
    author = commit_author(user, params)
    wanted = [author["GIT_AUTHOR_NAME"], author["GIT_AUTHOR_EMAIL"]] * 2
    found = {}
    # Both projects are checked before anything changes.
    for key, name in PROJECTS.items():
        project = get_project(gl, params["group"], key)
        if not project:
            fail(f"{params['group']}/{name} does not exist. Nothing changed.")
        pid, url = project["id"], repo_url(key, project, params)
        commits = [c["id"] for c in call(gl, "GET", f"/projects/{pid}/repository/commits?ref_name=main&per_page=2")]
        branches = sorted(b["name"] for b in call(gl, "GET", f"/projects/{pid}/repository/branches?per_page=100"))
        tags = sorted(t["name"] for t in call(gl, "GET", f"/projects/{pid}/repository/tags?per_page=100"))
        allowed_tags = {TAG} if key == "pipeline" else set()
        if len(commits) != 1 or branches != ["main"] or not set(tags) <= allowed_tags:
            fail(f"{name}: expected one commit on main, no other branch and no tag but {sorted(allowed_tags)}; found "
                 f"{len(commits)} commit(s), branches {branches}, tags {tags}. Nothing changed.")
        found[key] = (project, pid, url, commits[0], tags)
    for key, (project, pid, url, old, tags) in found.items():
        name = PROJECTS[key]
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            git(work, "init", "-q")
            git(work, "fetch", "-q", "--no-tags", url, "+refs/heads/main:refs/remotes/origin/main", env=auth)
            if git(work, "rev-parse", "refs/remotes/origin/main").strip() != old:
                fail(f"{name}: main changed while reading; {name} is unchanged. Run reauthor again.")
            if git(work, "rev-list", "--count", old).strip() != "1":
                fail(f"{name}: the commit on main has a parent; {name} is unchanged.")
            new = old
            if git(work, "log", "-1", "--format=%an%n%ae%n%cn%n%ce", old).splitlines() != wanted:
                tree = git(work, "rev-parse", f"{old}^{{tree}}").strip()
                message = git(work, "log", "-1", "--format=%B", old).strip()
                date = git(work, "log", "-1", "--format=%aI", old).strip()
                new = git(work, "commit-tree", tree, "-m", message,
                          env=dict(os.environ, **author, GIT_AUTHOR_DATE=date)).strip()
                # The lease refuses the push if main moved since it was read.
                force_push_main(gl, key, project, lambda: git(
                    work, "push", "-q", f"--force-with-lease=refs/heads/main:{old}", url, f"{new}:refs/heads/main",
                    env=auth))
                print(f"project {name}: commit on main rebuilt with the new author, same tree")
            else:
                print(f"project {name}: commit author already right, main unchanged")
            if key == "pipeline":
                retag(gl, project, work, url, new, author, auth, TAG in tags)
        if [c["id"] for c in call(gl, "GET", f"/projects/{pid}/repository/commits?ref_name=main&per_page=2")] != [new]:
            fail(f"{name}: main is not the rebuilt commit after the push")
        if key == "pipeline":
            tag = find(gl, f"/projects/{pid}/repository/tags/{q(TAG)}")
            if not tag or tag["commit"]["id"] != new:
                fail(f"opentofu-pipeline: tag {TAG} does not point at the rebuilt commit. Run reauthor again.")
    print("reauthor done. Next: python3 gitlab_setup.py verify")


# ---------------------------------------------------------------- runners

def vm_parameters(params, key):
    values = {"RUNNER_NAME": key, "GITLAB_URL": params["gitlab_url"]}
    if RUNNERS[key]["azure"]:
        values.update(AZURE_MODE=params["runner_identity"], CLIENT_ID=params["client_ids"][key],
                      TENANT_ID=params["tenant_id"])
    else:
        values["AZURE_MODE"] = "none"
    return values


def vm_run(params, key, name, script, values, secret=None):
    """Runs a script on the VM of a runner; az reads a secret from a private file, not the command line."""
    vm = params["runner_vms"][key]
    common = ["--resource-group", params["runner_resource_group"], "--vm-name", vm,
              "--name", name, "--subscription", params["subscription_id"]]
    plain = [f"{k}={v}" for k, v in values.items()]
    with tempfile.TemporaryDirectory() as tmp:
        protected = []
        if secret is not None:
            path = Path(tmp) / "protected"
            path.touch(mode=0o600)
            path.write_text(secret, encoding="utf-8")
            protected = ["--protected-parameters", f"@{path}"]
        create = subprocess.run(["az", "vm", "run-command", "create", *common, "--script", f"@{script}",
                                 "--parameters", *plain, *protected,
                                 "--async-execution", "false", "--timeout-in-seconds", "300", "--output", "none"],
                                capture_output=True, text=True)
    show = subprocess.run(["az", "vm", "run-command", "show", *common, "--expand", "instanceView",
                           "--query", "instanceView.{exit:exitCode, output:output, error:error}", "--output", "json"],
                          capture_output=True, text=True)
    subprocess.run(["az", "vm", "run-command", "delete", *common, "--yes"], capture_output=True, text=True)
    try:
        result = json.loads(show.stdout) if show.returncode == 0 else {}
    except ValueError:
        result = {}
    if create.returncode != 0 or result.get("exit") != 0:
        fail(f"{name} on {vm} failed: {result or create.stderr.strip()[:300]}")
    return result.get("output") or ""


def run_command(params, key, token):
    """Registers the runner on its VM."""
    return vm_run(params, key, f"register-runner-{key}", VM_SCRIPT, vm_parameters(params, key),
                  secret=f"RUNNER_TOKEN={token}")


def make_certificate(params, key, run=vm_run):
    """Creates client.pfx on the VM of plan or apply once; returns its public certificate for runner_sp_certificates."""
    if params["runner_identity"] != "certificate":
        fail('cert needs runner_identity = "certificate" in config.toml')
    output = run(params, key, f"make-certificate-{key}", CERT_SCRIPT, {"RUNNER_NAME": key})
    certs = PEM.findall(output)
    if "PRIVATE KEY" in output or len(certs) != 1:
        fail(f"make-certificate-{key} did not return exactly one public certificate; nothing printed")
    thumbprint = hashlib.sha1(base64.b64decode(certs[0])).hexdigest().upper()
    expiry = re.search(r"notAfter=(.+)", output)
    print(f"{key} on {params['runner_vms'][key]}: SHA-1 thumbprint {thumbprint}, valid until "
          f"{expiry.group(1).strip() if expiry else 'unknown'}", file=sys.stderr)
    body = certs[0].replace("\n", "\n    ")
    return f"  {key} = <<-EOT\n    -----BEGIN CERTIFICATE-----\n    {body}\n    -----END CERTIFICATE-----\n  EOT"


def create_runner(gl, params, key, register=run_command):
    spec = RUNNERS[key]
    project = get_project(gl, params["group"], spec["project"])
    if not project:
        fail(f"{params['group']}/{PROJECTS[spec['project']]} does not exist. Run apply first.")
    existing = call(gl, "GET", f"/projects/{project['id']}/runners?type=project_type&per_page=100")
    if any(r.get("description") == key for r in existing):
        fail(f"runner {key} already exists in {PROJECTS[spec['project']]}. "
             f"Delete it in GitLab and run 'gitlab-runner unregister --name {key}' on its VM first.")
    created = call(gl, "POST", "/user/runners",
                   {"runner_type": "project_type", "project_id": project["id"], "description": key,
                    "tag_list": [spec["tag"]], "run_untagged": False, "access_level": spec["access_level"],
                    "locked": True}, what=f"create runner {key}")
    try:
        output = register(params, key, created.pop("token"))
    except BaseException:
        try:
            call(gl, "DELETE", f"/runners/{created['id']}")
            print(f"runner {key}: deleted in GitLab again. If {params['runner_vms'][key]} lists it in "
                  f"config.toml, run 'gitlab-runner unregister --name {key}' there.", file=sys.stderr)
        except SetupError as err:
            print(f"runner {key}: delete it in GitLab by hand ({err})", file=sys.stderr)
        raise
    print(f"runner {key}: created in {PROJECTS[spec['project']]} and registered on {params['runner_vms'][key]}")
    print(output.strip())


# ---------------------------------------------------------------- verify

def verify(gl, params):
    rows = []

    def check(what, ok, detail=""):
        rows.append(("ok" if ok else "DIFF", what, detail))

    group = find(gl, f"/groups/{q(params['group'])}")
    check("group exists and is private", bool(group) and group.get("visibility") == "private")
    if group:
        group_vars = [v["key"] for v in call(gl, "GET", f"/groups/{q(params['group'])}/variables?per_page=100")]
        check("no group variables", not group_vars, ", ".join(group_vars))
    for key, name in PROJECTS.items():
        project = get_project(gl, params["group"], key) if group else None
        check(f"{name} exists", bool(project))
        if not project:
            continue
        pid = project["id"]
        diff = {k: project.get(k) for k, v in SETTINGS.items() if project.get(k) != v}
        check(f"{name} settings", not diff, str(diff) if diff else "")
        branches = call(gl, "GET", f"/projects/{pid}/protected_branches?per_page=100")
        check(f"{name} protected branches: main only, push no one, merge Maintainers",
              [b["name"] for b in branches] == ["main"] and main_protection_ok(branches[0], NO_ONE))
        tags = {t["name"]: levels(t["create_access_levels"])
                for t in call(gl, "GET", f"/projects/{pid}/protected_tags?per_page=100")}
        check(f"{name} protected tags", tags == {n: [lv] for n, lv in PROTECTED_TAGS[key].items()},
              ", ".join(tags))
        if key == "pipeline":
            check(f"{name} tag {TAG}", bool(find(gl, f"/projects/{pid}/repository/tags/{q(TAG)}")))
        if key == "infra":
            variables = {v["key"]: v for v in call(gl, "GET", f"/projects/{pid}/variables?per_page=100")}
            check(f"{name} variables: {', '.join(VARIABLES)} only, not protected",
                  set(variables) == set(VARIABLES)
                  and all(variables[n]["masked"] == s["masked"] and not variables[n]["protected"]
                          for n, s in VARIABLES.items()), ", ".join(variables))
        triggers = call(gl, "GET", f"/projects/{pid}/triggers?per_page=100")
        check(f"{name} has no pipeline trigger tokens", not triggers, f"{len(triggers)} found" if triggers else "")
        runners = call(gl, "GET", f"/projects/{pid}/runners?type=project_type&per_page=100")
        expected = sorted(r for r, s in RUNNERS.items() if s["project"] == key)
        found = sorted(r.get("description") or "" for r in runners)
        check(f"{name} project runners: {', '.join(expected)} only", found == expected, ", ".join(found))
        for rkey, spec in RUNNERS.items():
            if spec["project"] != key:
                continue
            match = [r for r in runners if r.get("description") == rkey]
            if len(match) != 1:
                check(f"runner {rkey}", False, f"{len(match)} found")
                continue
            detail = call(gl, "GET", f"/runners/{match[0]['id']}")
            check(f"runner {rkey}: tag {spec['tag']}, {spec['access_level']}, locked, no untagged jobs",
                  detail.get("tag_list") == [spec["tag"]] and detail.get("access_level") == spec["access_level"]
                  and detail.get("locked") is True and detail.get("run_untagged") is False)
            check(f"runner {rkey} online", detail.get("status") == "online", detail.get("status", ""))
    status, instance_vars = gl.request("GET", "/admin/ci/variables?per_page=100")
    if status == 200:
        bad = sorted(v["key"] for v in instance_vars if v["key"].startswith(("ARM_", "AZURE_", "TF_LOG")))
        check("no ARM_*, AZURE_* or TF_LOG variables at instance level", not bad, ", ".join(bad))
    else:
        check("instance variables readable (administrator token)", False, f"HTTP {status}")
    for state, what, detail in rows:
        print(f"{state:4}  {what}" + (f"  ({detail})" if detail else ""))
    bad = sum(1 for r in rows if r[0] != "ok")
    print(f"\n{len(rows) - bad} ok, {bad} differ")
    return bad == 0


# ---------------------------------------------------------------- main

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", default=str(HERE / "config.toml"))
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check", help="resolve the parameters; calls nothing in GitLab")
    sub.add_parser("apply", help="group, projects, first commits, tag, settings, protections, variables")
    sub.add_parser("runner", help="create one runner and register it on its VM").add_argument(
        "key", choices=list(RUNNERS))
    sub.add_parser("verify", help="compare GitLab with the baseline")
    sub.add_parser("reauthor", help="rebuild the single commit of both projects with the commit author")
    sub.add_parser("cert", help="create client.pfx on the VM of plan or apply; print the public certificate"
                   ).add_argument("key", choices=["plan", "apply"])
    args = parser.parse_args(argv)
    token = os.environ.pop("GITLAB_TOKEN", "")
    try:
        params = resolve(load_config(args.config), terraform_outputs, az_account, identities=args.command != "cert")
        if args.command == "cert":
            print(make_certificate(params, args.key))
            return 0
        if args.command == "check":
            print(f"group {params['group']}, runner identity {params['runner_identity']}")
            print("runner VMs: " + ", ".join(f"{k} on {v}" for k, v in params["runner_vms"].items()))
            print("GitLab URL, tenant, subscription, resource groups and client IDs: resolved (not printed)")
            print("commit author: " + ("config.toml" if any(params["commit_author"].values())
                                       else "name and public or commit email of the token owner"))
            return 0
        if not token:
            fail("GITLAB_TOKEN is not set. Read it without echo: read -rs GITLAB_TOKEN; export GITLAB_TOKEN")
        gl = GitLab(params["gitlab_url"], token)
        if args.command == "apply":
            apply(gl, params)
        elif args.command == "runner":
            create_runner(gl, params, args.key)
        elif args.command == "reauthor":
            reauthor(gl, params)
        else:
            return 0 if verify(gl, params) else 1
        return 0
    except (SetupError, OSError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
