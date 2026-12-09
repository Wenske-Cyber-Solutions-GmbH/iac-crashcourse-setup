"""Tests against an in-memory GitLab and a stubbed gitlab-runner; nothing real is touched."""
import base64
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import gitlab_setup as gs  # noqa: E402

TENANT = "00000000-0000-4000-8000-000000000001"
SUBSCRIPTION = "00000000-0000-4000-8000-000000000002"
PLAN_ID = "00000000-0000-4000-8000-000000000003"
APPLY_ID = "00000000-0000-4000-8000-000000000004"
SP_PLAN_ID = "00000000-0000-4000-8000-000000000005"
SP_APPLY_ID = "00000000-0000-4000-8000-000000000006"
OUTPUTS = {
    "gitlab_url": "https://gitlab.example.test/",
    "main_resource_group_name": "rg-runners",
    "lab_resource_group_name": "rg-target",
    "runner_vm_names": {"plan": "vm-plan", "apply": "vm-apply"},
    "runner_identity_client_ids": {"plan": PLAN_ID, "apply": APPLY_ID},
    "runner_sp_client_ids": {"plan": SP_PLAN_ID, "apply": SP_APPLY_ID},
}
ACCOUNT = {"tenant_id": TENANT, "subscription_id": SUBSCRIPTION}
GROUP = "iac-template"
ADMIN_TOKEN = "fake-admin-token-0123456789"


def params(**cfg):
    return gs.resolve({"group": GROUP, **cfg}, lambda: OUTPUTS, lambda: ACCOUNT)


def quiet():
    return contextlib.redirect_stdout(io.StringIO())


# GitLab 19.6 defaults of a new project, as far as the baseline touches them.
NEW_PROJECT = {
    "visibility": "private", "public_jobs": True, "shared_runners_enabled": True, "group_runners_enabled": True,
    "keep_latest_artifact": True, "protect_merge_request_pipelines": True,
    "ci_pipeline_variables_minimum_override_role": "developer", "only_allow_merge_if_pipeline_succeeds": False,
    "only_allow_merge_if_all_discussions_are_resolved": False, "allow_merge_on_skipped_pipeline": False,
}


def access(level):
    return [{"access_level": level, "user_id": None, "group_id": None}]


class FakeGitLab:
    """The part of the GitLab API the script uses, in memory."""

    def __init__(self, known_settings=None):
        self.token = ADMIN_TOKEN
        self.groups, self.projects, self.runners = {}, {}, {}
        self.instance_variables = []
        self.user = {"username": "admin", "name": "Administrator", "public_email": "",
                     "commit_email": "admin@example.test"}
        self.log = []
        self.next_id = 100
        self.known = set(gs.SETTINGS) if known_settings is None else set(known_settings)

    def new_id(self):
        self.next_id += 1
        return self.next_id

    def project(self, ref):
        if ref.isdigit():
            return self.projects.get(int(ref))
        return next((p for p in self.projects.values() if p["path_with_namespace"] == ref), None)

    def request(self, method, path, data=None):
        self.log.append((method, path))
        route, _, query = path.partition("?")
        args = urllib.parse.parse_qs(query)
        parts = [urllib.parse.unquote(p) for p in route.strip("/").split("/")]
        handler = getattr(self, "_" + "_".join([method.lower(), parts[0]]))
        return handler(parts[1:], data or {}, args)

    # groups
    def _get_groups(self, rest, data, args):
        group = self.groups.get(rest[0])
        if not group:
            return 404, {"message": "404 Group Not Found"}
        return (200, group.get("variables", [])) if rest[1:] == ["variables"] else (200, group)

    def _post_groups(self, rest, data, args):
        group = {"id": self.new_id(), "full_path": data["path"], "visibility": data["visibility"]}
        self.groups[data["path"]] = group
        return 201, group

    # projects and everything below them
    def _post_projects(self, rest, data, args):
        if rest:
            return self._post_projects_sub(self.project(rest[0]), rest[1], data)
        group = next(g for g in self.groups.values() if g["id"] == data["namespace_id"])
        pid = self.new_id()
        project = dict(NEW_PROJECT, id=pid, path_with_namespace=f"{group['full_path']}/{data['path']}",
                       http_url_to_repo=f"https://gitlab.example.test/{group['full_path']}/{data['path']}.git",
                       empty_repo=True, protected_branches=[], protected_tags=[], variables={}, tags=set())
        self.projects[pid] = project
        return 201, self.public(project)

    @staticmethod
    def public(project):
        return {k: v for k, v in project.items() if k not in ("protected_branches", "protected_tags", "variables", "tags")}

    def _get_projects(self, rest, data, args):
        project = self.project(rest[0])
        if not project:
            return 404, {"message": "404 Project Not Found"}
        if len(rest) == 1:
            return 200, self.public(project)
        kind = rest[1]
        if kind == "protected_branches":
            return 200, project["protected_branches"]
        if kind == "protected_tags":
            return 200, project["protected_tags"]
        if kind == "variables":
            return 200, list(project["variables"].values())
        if kind == "runners":
            return 200, [{"id": r["id"], "description": r["description"]} for r in self.runners.values()
                         if r["project_id"] == project["id"]]
        if kind == "pipelines":
            return 200, [] if project["empty_repo"] else [{"id": 1}]
        if kind == "triggers":
            return 200, project.get("triggers", [])
        if kind == "repository" and rest[2] == "tags":
            return (200, {"name": rest[3]}) if rest[3] in project["tags"] else (404, {"message": "404 Tag Not Found"})
        raise AssertionError(f"unexpected GET {rest}")

    def _put_projects(self, rest, data, args):
        project = self.project(rest[0])
        if len(rest) == 1:
            project.update({k: v for k, v in data.items() if k in self.known})
            return 200, self.public(project)
        assert rest[1] == "variables"
        project["variables"][rest[2]] = dict(data)
        return 200, data

    def _post_projects_sub(self, project, kind, data):
        if kind == "protected_branches":
            if any(b["name"] == data["name"] for b in project["protected_branches"]):
                return 409, {"message": "Protected branch already exists"}
            project["protected_branches"].append({
                "name": data["name"], "push_access_levels": access(data["push_access_level"]),
                "merge_access_levels": access(data["merge_access_level"]),
                "allow_force_push": data["allow_force_push"]})
            return 201, project["protected_branches"][-1]
        if kind == "protected_tags":
            project["protected_tags"].append({"name": data["name"],
                                              "create_access_levels": access(data["create_access_level"])})
            return 201, project["protected_tags"][-1]
        if kind == "variables":
            project["variables"][data["key"]] = dict(data)
            return 201, data
        raise AssertionError(f"unexpected POST {kind}")

    def _post_user(self, rest, data, args):
        assert rest == ["runners"]
        rid = self.new_id()
        self.runners[rid] = {"id": rid, "description": data["description"], "tag_list": data["tag_list"],
                             "access_level": data["access_level"], "locked": data["locked"],
                             "run_untagged": data["run_untagged"], "project_id": data["project_id"],
                             "status": "never_contacted"}
        return 201, {"id": rid, "token": f"glrt-fake-runner-token-{rid}", "token_expires_at": None}

    def _delete_projects(self, rest, data, args):
        project = self.project(rest[0])
        key = {"protected_branches": "protected_branches", "protected_tags": "protected_tags"}[rest[1]]
        project[key] = [e for e in project[key] if e["name"] != rest[2]]
        return 204, None

    def _get_user(self, rest, data, args):
        return 200, dict(self.user)

    def _get_runners(self, rest, data, args):
        runner = self.runners.get(int(rest[0]))
        return (200, dict(runner)) if runner else (404, {"message": "404 Not found"})

    def _delete_runners(self, rest, data, args):
        self.runners.pop(int(rest[0]))
        return 204, None

    def _get_admin(self, rest, data, args):
        return 200, self.instance_variables


def fake_push(record):
    def push(gl, key, project, params_):
        stored = gl.projects[project["id"]]
        main = next(b for b in stored["protected_branches"] if b["name"] == "main")
        record.append((key, main["push_access_levels"][0]["access_level"]))
        stored["empty_repo"] = False
        if key == "pipeline":
            stored["tags"].add(gs.TAG)
    return push


def online_register(gl):
    def register(params_, key, token):
        rid = int(token.rsplit("-", 1)[1])
        gl.runners[rid]["status"] = "online"
        return f"registered {key}"
    return register


def set_up(gl, p):
    with quiet(), mock.patch.object(gs, "push_first_commit", fake_push([])):
        gs.apply(gl, p)
        for key in gs.RUNNERS:
            gs.create_runner(gl, p, key, register=online_register(gl))


class Config(unittest.TestCase):
    def write(self, text):
        handle = tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False)
        handle.write(text)
        handle.close()
        self.addCleanup(os.unlink, handle.name)
        return handle.name

    def test_example_config_loads(self):
        cfg = gs.load_config(HERE / "config.example.toml")
        self.assertEqual(cfg["group"], "iac-template")
        self.assertEqual(cfg["runner_identity"], "managed")
        p = gs.resolve(cfg, lambda: OUTPUTS, lambda: ACCOUNT)
        self.assertEqual(p["runner_vms"], {"plan": "vm-plan", "apply": "vm-apply", "ci": "vm-plan"})
        self.assertEqual(p["tenant_id"], TENANT)

    def test_rejects_unknown_keys_bad_group_and_identity(self):
        for text in ('group = "a"\nextra = 1', 'group = "A/B"', 'group = "a"\nrunner_identity = "secret"',
                     'group = "a"\n[runner_vms]\nother = "vm"', ''):
            with self.subTest(text=text), self.assertRaises(gs.SetupError):
                gs.load_config(self.write(text))

    def test_missing_config_names_the_example(self):
        with self.assertRaisesRegex(gs.SetupError, "config.example.toml"):
            gs.load_config("/nonexistent/config.toml")


class Resolve(unittest.TestCase):
    def test_values_come_from_outputs_and_account(self):
        p = params()
        self.assertEqual(p["gitlab_url"], "https://gitlab.example.test")
        self.assertEqual((p["tenant_id"], p["subscription_id"]), (TENANT, SUBSCRIPTION))
        self.assertEqual((p["resource_group"], p["runner_resource_group"]), ("rg-target", "rg-runners"))
        self.assertEqual(p["runner_vms"], {"plan": "vm-plan", "apply": "vm-apply", "ci": "vm-plan"})
        self.assertEqual(p["client_ids"], {"plan": PLAN_ID, "apply": APPLY_ID})

    def test_certificate_mode_uses_the_service_principals(self):
        self.assertEqual(params(runner_identity="certificate")["client_ids"], {"plan": SP_PLAN_ID, "apply": SP_APPLY_ID})

    def test_config_overrides_win(self):
        p = params(runner_vms={"apply": "vm-other", "ci": "vm-ci"}, resource_group="rg-x")
        self.assertEqual(p["runner_vms"], {"plan": "vm-plan", "apply": "vm-other", "ci": "vm-ci"})
        self.assertEqual(p["resource_group"], "rg-x")

    def test_account_is_not_called_when_config_has_the_ids(self):
        def boom():
            raise AssertionError("az account show called")
        p = gs.resolve({"group": GROUP, "tenant_id": TENANT, "subscription_id": SUBSCRIPTION}, lambda: OUTPUTS, boom)
        self.assertEqual(p["tenant_id"], TENANT)

    def test_refuses_bad_values(self):
        cases = [
            {"gitlab_url": "http://gitlab.example.test"},
            {"tenant_id": "not-a-guid"},
            {"subscription_id": "12345"},
        ]
        for cfg in cases:
            with self.subTest(cfg=cfg), self.assertRaises(gs.SetupError):
                params(**cfg)

    def test_plan_and_ci_never_run_on_the_apply_vm(self):
        for vms in ({"plan": "vm-apply"}, {"ci": "vm-apply"}):
            with self.subTest(vms=vms), self.assertRaisesRegex(gs.SetupError, "apply identity"):
                params(runner_vms=vms)
        self.assertEqual(params(runner_identity="certificate", runner_vms={"apply": "vm-plan"})["runner_vms"]["apply"],
                         "vm-plan")

    def test_refuses_missing_or_shared_client_ids(self):
        for ids in ({"plan": PLAN_ID}, {"plan": PLAN_ID, "apply": "x"}, {"plan": PLAN_ID, "apply": PLAN_ID.upper()}):
            outputs = dict(OUTPUTS, runner_identity_client_ids=ids)
            with self.subTest(ids=ids), self.assertRaises(gs.SetupError):
                gs.resolve({"group": GROUP}, lambda: outputs, lambda: ACCOUNT)

    def test_cert_does_not_need_the_client_ids(self):
        outputs = {k: v for k, v in OUTPUTS.items() if k != "runner_sp_client_ids"}
        cfg = {"group": GROUP, "runner_identity": "certificate"}
        self.assertNotIn("client_ids", gs.resolve(cfg, lambda: outputs, lambda: ACCOUNT, identities=False))
        with self.assertRaisesRegex(gs.SetupError, r"runner_sp_client_ids\[plan\]"):
            gs.resolve(cfg, lambda: outputs, lambda: ACCOUNT)

    def test_missing_output_is_named(self):
        outputs = {k: v for k, v in OUTPUTS.items() if k != "runner_vm_names"}
        with self.assertRaisesRegex(gs.SetupError, r"runner_vm_names\[plan\]"):
            gs.resolve({"group": GROUP}, lambda: outputs, lambda: ACCOUNT)


class Apply(unittest.TestCase):
    def setUp(self):
        self.gl = FakeGitLab()
        self.p = params()
        self.pushes = []
        with quiet(), mock.patch.object(gs, "push_first_commit", fake_push(self.pushes)):
            gs.apply(self.gl, self.p)
        self.by_name = {p["path_with_namespace"].split("/")[1]: p for p in self.gl.projects.values()}

    def test_group_and_both_projects_exist_and_are_private(self):
        self.assertEqual(self.gl.groups[GROUP]["visibility"], "private")
        self.assertEqual(set(self.by_name), {"opentofu-pipeline", "azure-infra"})

    def test_settings_match_the_runbook_baseline(self):
        baseline = {
            "visibility": "private", "public_jobs": False, "shared_runners_enabled": False,
            "group_runners_enabled": False, "keep_latest_artifact": False, "protect_merge_request_pipelines": False,
            "ci_pipeline_variables_minimum_override_role": "no_one_allowed",
            "only_allow_merge_if_pipeline_succeeds": True, "only_allow_merge_if_all_discussions_are_resolved": True,
            "allow_merge_on_skipped_pipeline": False,
        }
        self.assertEqual(gs.SETTINGS, baseline)
        for project in self.by_name.values():
            self.assertEqual({k: project[k] for k in baseline}, baseline)

    def test_first_push_happens_while_main_is_protected_for_maintainers(self):
        self.assertEqual(sorted(self.pushes), [("infra", gs.MAINTAINER), ("pipeline", gs.MAINTAINER)])

    def test_main_ends_with_push_no_one_and_merge_maintainers(self):
        for project in self.by_name.values():
            (main,) = project["protected_branches"]
            self.assertEqual(main["name"], "main")
            self.assertTrue(gs.main_protection_ok(main, gs.NO_ONE))

    def test_only_the_pipeline_project_protects_tags(self):
        self.assertEqual([t["name"] for t in self.by_name["opentofu-pipeline"]["protected_tags"]], ["v*"])
        self.assertEqual(self.by_name["azure-infra"]["protected_tags"], [])

    def test_variables_are_unprotected_and_only_the_subscription_is_masked(self):
        variables = self.by_name["azure-infra"]["variables"]
        self.assertEqual(set(variables), set(gs.VARIABLES))
        self.assertEqual(variables["TF_VAR_subscription_id"]["value"], SUBSCRIPTION)
        self.assertEqual(variables["TF_VAR_resource_group_name"]["value"], "rg-target")
        self.assertEqual({k: (v["masked"], v["protected"]) for k, v in variables.items()},
                         {"TF_VAR_subscription_id": (True, False), "TF_VAR_resource_group_name": (False, False)})
        self.assertEqual(self.by_name["opentofu-pipeline"]["variables"], {})

    def test_main_is_tightened_only_after_the_first_pipeline_exists(self):
        gl, seen = FakeGitLab(), []

        def wait(gl_, key, project, **kwargs):
            main = gl_.projects[project["id"]]["protected_branches"][0]
            seen.append((key, main["push_access_levels"][0]["access_level"]))
        with quiet(), mock.patch.object(gs, "push_first_commit", fake_push([])), \
                mock.patch.object(gs, "wait_for_pipeline", wait):
            gs.apply(gl, self.p)
        self.assertEqual(sorted(seen), [("infra", gs.MAINTAINER), ("pipeline", gs.MAINTAINER)])

    def test_waiting_for_the_first_pipeline_has_a_limit(self):
        gl = FakeGitLab()
        with quiet():
            group = gs.ensure_group(gl, GROUP)
            project = gs.ensure_project(gl, group, "infra")
        with self.assertRaisesRegex(gs.SetupError, "no pipeline"):
            gs.wait_for_pipeline(gl, "infra", project, timeout=10, sleep=lambda s: None)

    def test_a_missing_tag_stops_the_run(self):
        def push_without_tag(gl, key, project, params_):
            fake_push([])(gl, key, project, params_)
            gl.projects[project["id"]]["tags"].clear()
        with quiet(), mock.patch.object(gs, "push_first_commit", push_without_tag), \
                self.assertRaisesRegex(gs.SetupError, "no tag"):
            gs.apply(FakeGitLab(), self.p)

    def test_second_run_changes_nothing_and_pushes_nothing(self):
        self.gl.log.clear()
        pushes = []
        with quiet(), mock.patch.object(gs, "push_first_commit", fake_push(pushes)):
            gs.apply(self.gl, self.p)
        writes = [(m, path) for m, path in self.gl.log if m in ("POST", "DELETE")]
        self.assertEqual(pushes, [])
        self.assertEqual(writes, [])

    def test_a_loosened_main_protection_is_tightened_again(self):
        project = self.by_name["azure-infra"]
        project["protected_branches"][0]["push_access_levels"] = access(gs.MAINTAINER)
        with quiet():
            gs.apply(self.gl, self.p)
        self.assertTrue(gs.main_protection_ok(project["protected_branches"][0], gs.NO_ONE))

    def test_force_push_on_main_is_switched_off_again(self):
        project = self.by_name["azure-infra"]
        project["protected_branches"][0]["allow_force_push"] = True
        self.assertFalse(gs.main_protection_ok(project["protected_branches"][0], gs.NO_ONE))
        with quiet():
            gs.apply(self.gl, self.p)
        self.assertFalse(project["protected_branches"][0]["allow_force_push"])

    def test_refuses_extra_protected_branches_tags_and_variables(self):
        project = self.by_name["azure-infra"]
        extras = [
            ("protected_branches", {"name": "release", "push_access_levels": access(40),
                                    "merge_access_levels": access(40)}),
            ("protected_tags", {"name": "v*", "create_access_levels": access(40)}),
        ]
        for kind, entry in extras:
            project[kind].append(entry)
            with self.subTest(kind=kind), quiet(), self.assertRaises(gs.SetupError):
                gs.apply(self.gl, self.p)
            project[kind].remove(entry)
        project["variables"]["ARM_CLIENT_ID"] = {"key": "ARM_CLIENT_ID"}
        with quiet(), self.assertRaisesRegex(gs.SetupError, "ARM_CLIENT_ID"):
            gs.apply(self.gl, self.p)

    def test_a_user_specific_push_rule_counts_as_a_difference(self):
        main = self.by_name["azure-infra"]["protected_branches"][0]
        # GitLab stores a rule for one user with the access level of a Maintainer.
        main["merge_access_levels"] = [{"access_level": gs.MAINTAINER, "user_id": 7, "group_id": None}]
        self.assertFalse(gs.main_protection_ok(main, gs.NO_ONE))

    def test_settings_gitlab_does_not_know_stop_the_run(self):
        gl = FakeGitLab(known_settings=set(gs.SETTINGS) - {"protect_merge_request_pipelines"})
        with quiet(), mock.patch.object(gs, "push_first_commit", fake_push([])), \
                self.assertRaisesRegex(gs.SetupError, "protect_merge_request_pipelines"):
            gs.apply(gl, self.p)


class Runners(unittest.TestCase):
    def setUp(self):
        self.gl = FakeGitLab()
        self.p = params()
        with quiet(), mock.patch.object(gs, "push_first_commit", fake_push([])):
            gs.apply(self.gl, self.p)

    def create(self, key, register=None):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            gs.create_runner(self.gl, self.p, key, register=register or online_register(self.gl))
        return out.getvalue()

    def test_each_runner_gets_its_tag_protection_and_lock(self):
        for key in gs.RUNNERS:
            self.create(key)
        got = {r["description"]: (r["tag_list"], r["access_level"], r["locked"], r["run_untagged"])
               for r in self.gl.runners.values()}
        self.assertEqual(got, {
            "plan": (["protected-branch-false"], "not_protected", True, False),
            "apply": (["protected-branch-true"], "ref_protected", True, False),
            "ci": (["ci-lint"], "not_protected", True, False),
        })

    def test_runners_belong_to_their_project(self):
        for key in gs.RUNNERS:
            self.create(key)
        names = {p["id"]: p["path_with_namespace"].split("/")[1] for p in self.gl.projects.values()}
        got = {r["description"]: names[r["project_id"]] for r in self.gl.runners.values()}
        self.assertEqual(got, {"plan": "azure-infra", "apply": "azure-infra", "ci": "opentofu-pipeline"})

    def test_each_token_goes_to_its_own_runner_and_is_not_printed(self):
        seen = {}

        def register(params_, key, token):
            seen[key] = token
            return "ok"
        output = "".join(self.create(key, register) for key in gs.RUNNERS)
        by_id = {r["description"]: r["id"] for r in self.gl.runners.values()}
        self.assertEqual({k: int(t.rsplit("-", 1)[1]) for k, t in seen.items()}, by_id)
        self.assertNotIn("glrt-", output)

    def test_existing_runner_is_refused(self):
        self.create("plan")
        with self.assertRaisesRegex(gs.SetupError, "already exists"):
            self.create("plan")

    def test_any_failure_deletes_the_runner_again(self):
        def broken(params_, key, token):
            raise ValueError("unexpected output")
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(ValueError):
            self.create("plan", broken)
        self.assertEqual(self.gl.runners, {})

    def test_failed_registration_deletes_the_runner_again(self):
        def broken(params_, key, token):
            raise gs.SetupError("run command failed")
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(gs.SetupError):
            self.create("apply", broken)
        self.assertEqual(self.gl.runners, {})
        self.create("apply")  # and a rerun works

    def test_vm_parameters(self):
        self.assertEqual(gs.vm_parameters(self.p, "plan"), {
            "RUNNER_NAME": "plan", "GITLAB_URL": "https://gitlab.example.test",
            "AZURE_MODE": "managed", "CLIENT_ID": PLAN_ID, "TENANT_ID": TENANT})
        self.assertEqual(gs.vm_parameters(self.p, "apply")["CLIENT_ID"], APPLY_ID)
        self.assertEqual(gs.vm_parameters(params(runner_identity="certificate"), "apply")["AZURE_MODE"], "certificate")
        self.assertEqual(gs.vm_parameters(self.p, "ci"),
                         {"RUNNER_NAME": "ci", "GITLAB_URL": "https://gitlab.example.test", "AZURE_MODE": "none"})


class RunCommand(unittest.TestCase):
    TOKEN = "glrt-fake-token-for-the-test"

    def run_with(self, show_stdout):
        calls = []

        def fake_run(argv, **kwargs):
            calls.append(argv)
            if argv[:4] == ["az", "vm", "run-command", "create"]:
                secret = Path(argv[argv.index("--protected-parameters") + 1][1:])
                calls.append(("secret", secret.read_text(), stat.S_IMODE(secret.stat().st_mode)))
                return subprocess.CompletedProcess(argv, 0, "", "")
            if argv[:4] == ["az", "vm", "run-command", "show"]:
                return subprocess.CompletedProcess(argv, 0, show_stdout, "")
            return subprocess.CompletedProcess(argv, 0, "", "")
        with mock.patch.object(gs.subprocess, "run", side_effect=fake_run):
            try:
                return calls, gs.run_command(params(), "apply", self.TOKEN), None
            except gs.SetupError as err:
                return calls, None, err

    def test_token_travels_only_in_a_private_file(self):
        calls, output, err = self.run_with(json.dumps({"exit": 0, "output": "registered", "error": ""}))
        self.assertIsNone(err)
        self.assertEqual(output, "registered")
        argvs = [c for c in calls if isinstance(c, list)]
        self.assertFalse(any(self.TOKEN in arg for argv in argvs for arg in argv))
        (secret,) = [c for c in calls if c[0] == "secret"]
        self.assertEqual(secret[1:], (f"RUNNER_TOKEN={self.TOKEN}", 0o600))

    def test_runs_on_the_vm_of_the_runner_and_cleans_up(self):
        calls, _, _ = self.run_with(json.dumps({"exit": 0, "output": "", "error": ""}))
        create, show, delete = [c for c in calls if isinstance(c, list)]
        self.assertEqual(create[create.index("--vm-name") + 1], "vm-apply")
        self.assertEqual(create[create.index("--resource-group") + 1], "rg-runners")
        self.assertIn(f"CLIENT_ID={APPLY_ID}", create)
        self.assertEqual(delete[:4], ["az", "vm", "run-command", "delete"])

    def test_non_zero_exit_fails(self):
        _, _, err = self.run_with(json.dumps({"exit": 1, "output": "", "error": "already registered"}))
        self.assertIn("already registered", str(err))

    def test_without_a_secret_there_are_no_protected_parameters(self):
        calls = []

        def fake_run(argv, **kwargs):
            calls.append(argv)
            return subprocess.CompletedProcess(argv, 0, json.dumps({"exit": 0, "output": "", "error": ""}), "")
        with mock.patch.object(gs.subprocess, "run", side_effect=fake_run):
            gs.vm_run(params(), "plan", "make-certificate-plan", gs.CERT_SCRIPT, {"RUNNER_NAME": "plan"})
        self.assertNotIn("--protected-parameters", calls[0])
        self.assertEqual(calls[0][calls[0].index("--script") + 1], f"@{gs.CERT_SCRIPT}")


def pem(der):
    b64 = base64.b64encode(der).decode()
    return "-----BEGIN CERTIFICATE-----\n" + "\n".join(b64[i:i + 64] for i in range(0, len(b64), 64)) + \
        "\n-----END CERTIFICATE-----\n"


class Certificate(unittest.TestCase):
    DER = bytes(range(256)) * 3
    PEM = pem(DER)
    OUTPUT = "notAfter=Dec  6 12:00:00 2027 GMT\n" + PEM

    def make(self, key, output, identity="certificate"):
        calls = []

        def fake_run(p, k, name, script, values, secret=None):
            calls.append((p["runner_vms"][k], name, script, values, secret))
            return output
        p = gs.resolve({"group": GROUP, "runner_identity": identity}, lambda: OUTPUTS, lambda: ACCOUNT, identities=False)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            return gs.make_certificate(p, key, run=fake_run), calls, err.getvalue()

    def test_each_key_runs_on_its_own_vm_without_a_secret(self):
        for key, vm in (("plan", "vm-plan"), ("apply", "vm-apply")):
            _, calls, _ = self.make(key, self.OUTPUT)
            with self.subTest(key=key):
                self.assertEqual(calls, [(vm, f"make-certificate-{key}", gs.CERT_SCRIPT, {"RUNNER_NAME": key}, None)])

    def test_returns_a_terraform_entry_and_prints_the_thumbprint(self):
        entry, _, err = self.make("apply", self.OUTPUT)
        lines = entry.splitlines()
        self.assertEqual((lines[0], lines[-1]), ("  apply = <<-EOT", "  EOT"))
        self.assertEqual("\n".join(line[4:] for line in lines[1:-1]) + "\n", self.PEM)
        self.assertIn(hashlib.sha1(self.DER).hexdigest().upper(), err)
        self.assertIn("2027", err)

    def test_refuses_anything_but_one_public_certificate(self):
        key = "-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----\n"
        for output in ("", self.PEM + self.PEM, self.OUTPUT + key):
            with self.subTest(output=output[:40]), self.assertRaisesRegex(gs.SetupError, "exactly one"):
                self.make("plan", output)

    def test_managed_mode_creates_nothing(self):
        with self.assertRaisesRegex(gs.SetupError, "certificate"):
            self.make("plan", self.OUTPUT, identity="managed")


class CertificateScript(unittest.TestCase):
    def setUp(self):
        openssl = shutil.which("openssl")
        version = subprocess.run([openssl, "version"], capture_output=True, text=True).stdout if openssl else ""
        if not re.match(r"OpenSSL [3-9]", version):
            self.skipTest("needs OpenSSL 3 or later, as on the runner VMs")
        self.openssl = openssl
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.work = Path(tmp.name) / "runner", Path(tmp.name) / "work"
        self.work.mkdir()
        self.env = {"PATH": f"{Path(openssl).parent}:/usr/bin:/bin", "RUNNER_DIR": str(self.root),
                    "TMPDIR": str(self.work)}

    def run_script(self, name):
        return subprocess.run(["sh", str(gs.CERT_SCRIPT)], env={**self.env, "RUNNER_NAME": name},
                              capture_output=True, text=True)

    def ssl(self, *args, data=None):
        return subprocess.run([self.openssl, *args], input=data, capture_output=True, text=True, check=True).stdout

    def test_creates_the_pfx_once_and_prints_only_its_public_certificate(self):
        pfx = self.root / "azure" / "plan" / "client.pfx"
        pfx.parent.mkdir(parents=True, mode=0o755)
        pfx.with_name("client.pfx.new").write_text("left from an aborted run")
        pfx.with_name("client.pfx.new").chmod(0o644)
        first = self.run_script("plan")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(stat.S_IMODE(pfx.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(pfx.parent.stat().st_mode), 0o700)
        self.assertEqual(len(gs.PEM.findall(first.stdout)), 1)
        self.assertNotIn("PRIVATE KEY", first.stdout + first.stderr)
        self.assertEqual(list(self.work.iterdir()), [])
        info = subprocess.run([self.openssl, "pkcs12", "-info", "-noout", "-passin", "pass:", "-in", str(pfx)],
                              capture_output=True, text=True, check=True)
        self.assertIn("pbeWithSHA1And3-KeyTripleDES-CBC", info.stdout + info.stderr)
        key =self.ssl("pkcs12", "-in", str(pfx), "-passin", "pass:", "-nocerts", "-noenc")
        cert = re.search(r"-----BEGIN CERTIFICATE-----.+?-----END CERTIFICATE-----\n", first.stdout, re.S).group(0)
        self.assertEqual(self.ssl("pkey", "-pubout", data=key), self.ssl("x509", "-pubkey", "-noout", data=cert))
        data = pfx.read_bytes()
        second = self.run_script("plan")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(pfx.read_bytes(), data)
        self.assertEqual(gs.PEM.findall(second.stdout), gs.PEM.findall(first.stdout))

    def test_only_plan_and_apply_get_a_certificate(self):
        for name in ("ci", "other"):
            proc = self.run_script(name)
            with self.subTest(name=name):
                self.assertEqual(proc.returncode, 2)
                self.assertFalse((self.root / "azure").exists())


class Author(unittest.TestCase):
    USER = {"username": "admin", "name": "Administrator", "public_email": "", "commit_email": "commit@example.test"}

    def author(self, user, **cfg):
        a = gs.commit_author(dict(self.USER, **user), params(**cfg))
        return a["GIT_AUTHOR_NAME"], a["GIT_AUTHOR_EMAIL"]

    def test_token_owner_with_public_email_first(self):
        self.assertEqual(self.author({}), ("Administrator", "commit@example.test"))
        self.assertEqual(self.author({"public_email": "public@example.test"}), ("Administrator", "public@example.test"))

    def test_config_wins(self):
        self.assertEqual(self.author({}, commit_author_name="Template", commit_author_email="t@example.test"),
                         ("Template", "t@example.test"))

    def test_missing_name_or_email_stops(self):
        for user in ({"name": ""}, {"commit_email": ""}):
            with self.subTest(user=user), self.assertRaises(gs.SetupError):
                self.author(user)

    def test_config_rejects_values_git_cannot_carry(self):
        for cfg in ({"commit_author_name": "A <b>"}, {"commit_author_email": "no-at-sign"},
                    {"commit_author_email": "a b@example.test"}):
            with self.subTest(cfg=cfg), tempfile.NamedTemporaryFile("w", suffix=".toml") as f:
                f.write(f'group = "{GROUP}"\n' + "".join(f'{k} = "{v}"\n' for k, v in cfg.items()))
                f.flush()
                with self.assertRaisesRegex(gs.SetupError, "git author"):
                    gs.load_config(f.name)


def run_git(cwd, *args, env=None):
    return subprocess.run(["git", "-c", "core.hooksPath=/dev/null", *args], cwd=cwd, env=env, check=True,
                          capture_output=True, text=True).stdout


class RepoGitLab(FakeGitLab):
    """FakeGitLab whose repository endpoints read local bare repositories."""

    def __init__(self, root):
        super().__init__()
        self.root = root

    def bare(self, project):
        return self.root / f"{project['path_with_namespace']}.git"

    def _get_projects(self, rest, data, args):
        if len(rest) > 2 and rest[1] == "repository":
            bare, what = self.bare(self.project(rest[0])), rest[2:]
            if what == ["commits"]:
                ids = run_git(bare, "rev-list", "--max-count", args["per_page"][0], args["ref_name"][0]).split()
                return 200, [{"id": i} for i in ids]
            if what in (["branches"], ["tags"]):
                refs = {"branches": "refs/heads", "tags": "refs/tags"}[what[0]]
                return 200, [{"name": n} for n in run_git(bare, "for-each-ref", "--format=%(refname:short)", refs).split()]
            if what[0] == "tags":
                found = subprocess.run(["git", "rev-parse", "-q", "--verify", f"refs/tags/{what[1]}^{{commit}}"],
                                       cwd=bare, capture_output=True, text=True)
                if found.returncode != 0:
                    return 404, {"message": "404 Tag Not Found"}
                return 200, {"name": what[1], "commit": {"id": found.stdout.strip()}}
        return super()._get_projects(rest, data, args)

    def _delete_projects(self, rest, data, args):
        if rest[1] == "repository":
            run_git(self.bare(self.project(rest[0])), "tag", "-d", rest[3])
            return 204, None
        return super()._delete_projects(rest, data, args)


OLD = {"GIT_AUTHOR_NAME": "Old Author", "GIT_AUTHOR_EMAIL": "old@example.test", "GIT_COMMITTER_NAME": "Old Author",
       "GIT_COMMITTER_EMAIL": "old@example.test", "GIT_AUTHOR_DATE": "2026-12-01T10:00:00+00:00"}


class Reauthor(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.gl = RepoGitLab(self.root)
        self.p = dict(params(), gitlab_url=f"file://{self.root}")
        self.env = dict(os.environ, **OLD)
        for key, name in gs.PROJECTS.items():
            bare = self.root / GROUP / f"{name}.git"
            run_git(self.root, "init", "-q", "--bare", "-b", "main", str(bare))
            work = self.root / f"work-{key}"
            work.mkdir()
            (work / "README.md").write_text(f"{name}\n")
            run_git(work, "init", "-q", "-b", "main")
            run_git(work, "add", ".")
            run_git(work, "commit", "-q", "-m", gs.COMMIT_MESSAGES[key], env=self.env)
            refs = ["main"]
            if key == "pipeline":
                run_git(work, "tag", "-a", gs.TAG, "-m", gs.TAG, env=self.env)
                refs.append(gs.TAG)
            run_git(work, "push", "-q", str(bare), *refs)
        with quiet(), mock.patch.object(gs, "push_first_commit", fake_push([])):
            gs.apply(self.gl, self.p)
        for project in self.gl.projects.values():
            project["http_url_to_repo"] = f"file://{self.root}/{project['path_with_namespace']}.git"
        self.pushes = []

    def bare(self, key):
        return self.root / GROUP / f"{gs.PROJECTS[key]}.git"

    def main_protection(self, key):
        project = next(p for p in self.gl.projects.values() if p["path_with_namespace"].endswith(gs.PROJECTS[key]))
        return next(b for b in project["protected_branches"] if b["name"] == "main")

    def reauthor(self, before_push=None):
        real_git = gs.git

        def recording_git(cwd, *args, env=None):
            if args[0] == "push":
                key = "pipeline" if "opentofu-pipeline" in " ".join(args) else "infra"
                main = self.main_protection(key)
                self.pushes.append((key, args[-1], main["push_access_levels"][0]["access_level"],
                                    main["allow_force_push"]))
                if before_push:
                    before_push(key, args)
            return real_git(cwd, *args, env=env)
        with quiet(), mock.patch.object(gs, "git", recording_git):
            gs.reauthor(self.gl, self.p)

    def show(self, key, ref, fmt):
        return run_git(self.bare(key), "log", "-1", f"--format={fmt}", ref).strip()

    def test_rebuilds_both_commits_and_the_tag_with_the_same_tree(self):
        before = {k: (self.show(k, "main", "%T"), self.show(k, "main", "%B"), self.show(k, "main", "%aI"))
                  for k in gs.PROJECTS}
        self.reauthor()
        for key in gs.PROJECTS:
            with self.subTest(key=key):
                self.assertEqual(run_git(self.bare(key), "rev-list", "--count", "main").strip(), "1")
                self.assertEqual(self.show(key, "main", "%an <%ae> %cn <%ce>"),
                                 "Administrator <admin@example.test> Administrator <admin@example.test>")
                self.assertEqual((self.show(key, "main", "%T"), self.show(key, "main", "%B"),
                                  self.show(key, "main", "%aI")), before[key])
                self.assertTrue(gs.main_protection_ok(self.main_protection(key), gs.NO_ONE))
        tag = run_git(self.bare("pipeline"), "cat-file", "tag", gs.TAG)
        self.assertIn("tagger Administrator <admin@example.test>", tag)
        self.assertEqual(run_git(self.bare("pipeline"), "rev-parse", f"{gs.TAG}^{{commit}}"),
                         run_git(self.bare("pipeline"), "rev-parse", "main"))

    def test_force_push_happens_only_while_main_allows_it(self):
        self.reauthor()
        branch_pushes = [p for p in self.pushes if p[1].endswith(":refs/heads/main")]
        self.assertEqual([p[0] for p in branch_pushes], ["pipeline", "infra"])
        self.assertTrue(all(p[2:] == (gs.MAINTAINER, True) for p in branch_pushes))
        (tag_push,) = [p for p in self.pushes if "refs/tags/" in p[1]]
        self.assertEqual(tag_push[2:], (gs.NO_ONE, False))

    def test_second_run_changes_nothing(self):
        self.reauthor()
        heads = {k: run_git(self.bare(k), "rev-parse", "main", gs.TAG if k == "pipeline" else "main") for k in gs.PROJECTS}
        self.pushes.clear()
        self.gl.log.clear()
        self.reauthor()
        self.assertEqual(self.pushes, [])
        self.assertFalse(any(m in ("POST", "DELETE") for m, _ in self.gl.log))
        self.assertEqual(heads, {k: run_git(self.bare(k), "rev-parse", "main", gs.TAG if k == "pipeline" else "main")
                                 for k in gs.PROJECTS})

    def test_a_tag_by_the_old_tagger_is_created_again(self):
        self.reauthor()
        bare = self.bare("pipeline")
        run_git(bare, "tag", "-f", "-a", gs.TAG, "-m", gs.TAG, "main", env=self.env)
        self.reauthor()
        self.assertIn("tagger Administrator <admin@example.test>", run_git(bare, "cat-file", "tag", gs.TAG))
        self.assertEqual(run_git(bare, "rev-parse", f"{gs.TAG}^{{commit}}"), run_git(bare, "rev-parse", "main"))

    def assert_refused_and_unchanged(self):
        before = run_git(self.bare("pipeline"), "rev-parse", "main")
        self.gl.log.clear()
        with self.assertRaisesRegex(gs.SetupError, "Nothing changed"):
            self.reauthor()
        self.assertEqual(run_git(self.bare("pipeline"), "rev-parse", "main"), before)
        self.assertFalse(any(m in ("POST", "DELETE") for m, _ in self.gl.log))

    def test_refuses_a_second_commit_and_changes_nothing(self):
        work = self.root / "work-infra"
        run_git(work, "commit", "-q", "--allow-empty", "-m", "second", env=self.env)
        run_git(work, "push", "-q", str(self.bare("infra")), "main")
        self.assert_refused_and_unchanged()

    def test_refuses_another_branch_and_changes_nothing(self):
        run_git(self.root / "work-infra", "push", "-q", str(self.bare("infra")), "main:refs/heads/feature")
        self.assert_refused_and_unchanged()

    def test_refuses_another_tag_and_changes_nothing(self):
        run_git(self.root / "work-infra", "push", "-q", str(self.bare("infra")), "main:refs/tags/v9")
        self.assert_refused_and_unchanged()

    def test_protection_comes_back_when_the_push_fails(self):
        def boom(key, args):
            raise gs.SetupError("push refused")
        with self.assertRaisesRegex(gs.SetupError, "push refused"):
            self.reauthor(before_push=boom)
        self.assertTrue(gs.main_protection_ok(self.main_protection("pipeline"), gs.NO_ONE))

    def test_the_lease_refuses_a_main_that_moved(self):
        def move(key, args):
            if args[-1].endswith(":refs/heads/main"):
                run_git(self.root / "work-pipeline", "commit", "-q", "--allow-empty", "-m", "moved", env=self.env)
                run_git(self.root / "work-pipeline", "push", "-q", str(self.bare("pipeline")), "main")
        with self.assertRaisesRegex(gs.SetupError, "git push failed"):
            self.reauthor(before_push=move)
        self.assertEqual(self.show("pipeline", "main", "%s"), "moved")
        self.assertTrue(gs.main_protection_ok(self.main_protection("pipeline"), gs.NO_ONE))

    def test_a_failed_restore_is_reported(self):
        real_post = self.gl._post_projects_sub
        calls = []

        def post(project, kind, data):
            calls.append(kind)
            if kind == "protected_branches" and not data["allow_force_push"]:
                return 500, {"message": "down"}
            return real_post(project, kind, data)
        with mock.patch.object(self.gl, "_post_projects_sub", post), \
                self.assertRaisesRegex(gs.SetupError, "NOT protected.*apply"):
            self.reauthor()


class Verify(unittest.TestCase):
    def setUp(self):
        self.gl = FakeGitLab()
        self.p = params()
        set_up(self.gl, self.p)

    def verify(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ok = gs.verify(self.gl, self.p)
        return ok, out.getvalue()

    def test_a_complete_setup_passes(self):
        ok, out = self.verify()
        self.assertTrue(ok, out)
        self.assertNotIn("DIFF", out)

    def test_differences_are_reported(self):
        def infra():
            return next(p for p in self.gl.projects.values() if p["path_with_namespace"].endswith("azure-infra"))

        def runner(name):
            return next(r for r in self.gl.runners.values() if r["description"] == name)
        cases = [
            lambda: infra().update(public_jobs=True),
            lambda: infra()["protected_tags"].append({"name": "v*", "create_access_levels": access(40)}),
            lambda: infra()["variables"]["TF_VAR_subscription_id"].update(protected=True),
            lambda: runner("apply").update(access_level="not_protected"),
            lambda: runner("plan").update(status="offline"),
            lambda: self.gl.instance_variables.append({"key": "ARM_USE_MSI"}),
            lambda: self.gl.instance_variables.append({"key": "AZURE_CLIENT_SECRET"}),
            lambda: self.gl.groups[GROUP].setdefault("variables", []).append({"key": "TF_VAR_x"}),
            lambda: infra().setdefault("triggers", []).append({"id": 1}),
            lambda: self.gl.runners.update({999: {"id": 999, "description": "spare", "project_id": infra()["id"]}}),
        ]
        for change in cases:
            self.setUp()
            change()
            ok, out = self.verify()
            with self.subTest(out=out):
                self.assertFalse(ok)
                self.assertEqual(out.count("DIFF"), 1)

    def test_missing_group_fails(self):
        self.gl = FakeGitLab()
        ok, out = self.verify()
        self.assertFalse(ok)
        self.assertIn("DIFF  group exists", out)


class Export(unittest.TestCase):
    def export(self, key):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        dest = Path(tmp.name)
        files = gs.export_tree(key, gs.SOURCES[key], dest, GROUP)
        return dest, files

    def test_pipeline_export_holds_the_component_and_no_cache(self):
        _, files = self.export("pipeline")
        self.assertIn("templates/validate-plan-apply.yml", files)
        self.assertFalse(any("__pycache__" in f for f in files))

    @unittest.skipUnless(__import__("importlib").util.find_spec("yaml"), "PyYAML not installed")
    def test_pipeline_export_passes_its_own_tests(self):
        dest, _ = self.export("pipeline")
        proc = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"], cwd=dest,
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr[-2000:])

    def test_infra_export_includes_the_component_from_the_group(self):
        dest, files = self.export("infra")
        ci = (dest / ".gitlab-ci.yml").read_text()
        self.assertIn(f"$CI_SERVER_FQDN/{GROUP}/opentofu-pipeline/validate-plan-apply@{gs.TAG}", ci)
        self.assertNotIn("<group>", ci)
        self.assertIn("terraform/main.tf", files)
        self.assertFalse(any(f.startswith(("stacks/", ".terraform/")) or "/.terraform/" in f for f in files))

    def test_exports_hold_no_secret_files(self):
        for key in gs.PROJECTS:
            _, files = self.export(key)
            self.assertEqual([f for f in files if gs.FORBIDDEN_FILE.search(f)], [])

    def test_refuses_a_secret_file_that_is_not_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src"
            src.mkdir()
            subprocess.run(["git", "init", "-q"], cwd=src, check=True)
            (src / "main.tf").write_text("")
            (src / "client.pfx").write_text("")
            with self.assertRaisesRegex(gs.SetupError, "client.pfx"):
                gs.export_tree("pipeline", src, Path(tmp) / "dest", GROUP)

    def test_refuses_a_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src"
            src.mkdir()
            subprocess.run(["git", "init", "-q"], cwd=src, check=True)
            (src / "main.tf").symlink_to("/etc/hosts")
            with self.assertRaisesRegex(gs.SetupError, "main.tf"):
                gs.export_tree("pipeline", src, Path(tmp) / "dest", GROUP)

    def test_forbidden_file_pattern(self):
        for name in (".env", "a/.env", ".env.local", ".env.example", "x.pem", "d/x.key", "client.pfx", "prod.tfvars",
                     "x.tfvars.json", "terraform.tfstate", "terraform.tfstate.backup", "terraform.tfstate.1.backup",
                     "plan.tfplan", "terraform/plan.txt", "plan.json", "plan-report.json", ".terraformrc", "id_rsa",
                     "id_ed25519.pub", "credentials.json"):
            self.assertTrue(gs.FORBIDDEN_FILE.search(name), name)
        for name in ("README.md", "keys.md", "terraform/main.tf", ".terraform.lock.hcl", "templates/x.yml"):
            self.assertFalse(gs.FORBIDDEN_FILE.search(name), name)


class Push(unittest.TestCase):
    def setUp(self):
        self.gl = FakeGitLab()
        self.p = params()
        self.project = {"id": 1, "http_url_to_repo": "https://gitlab.example.test/iac-template/opentofu-pipeline.git"}

    def push(self, project):
        calls = []

        def fake_git(cwd, *args, env=None):
            calls.append((args, env))
            return ""
        with quiet(), mock.patch.object(gs, "git", fake_git), \
                mock.patch.object(gs, "export_tree", lambda *a: []), \
                mock.patch.dict(os.environ, {"GITLAB_TOKEN": ADMIN_TOKEN}):
            os.environ.pop("GITLAB_TOKEN")
            gs.push_first_commit(self.gl, "pipeline", project, self.p)
        return calls

    def test_token_only_in_the_header_of_the_push(self):
        calls = self.push(self.project)
        self.assertFalse(any(ADMIN_TOKEN in arg for args, _ in calls for arg in args))
        (push,) = [(args, env) for args, env in calls if args[0] == "push"]
        self.assertEqual(push[0][:3], ("push", "--atomic", "-q"))
        self.assertEqual(push[0][3:], (self.project["http_url_to_repo"], "main", gs.TAG))
        self.assertEqual([push[1][k] for k in ("GIT_CONFIG_COUNT", "GIT_CONFIG_KEY_1", "GIT_CONFIG_VALUE_1")],
                         ["2", "http.followRedirects", "false"])
        header = push[1]["GIT_CONFIG_VALUE_0"]
        self.assertEqual(gs.base64.b64decode(header.split()[-1]).decode(), f"admin:{ADMIN_TOKEN}")
        others = [env or {} for args, env in calls if args[0] != "push"]
        self.assertFalse(any("GIT_CONFIG_VALUE_0" in env or ADMIN_TOKEN in env.values() for env in others))
        self.assertNotIn("GITLAB_TOKEN", push[1])

    def test_commit_and_tag_carry_the_commit_author(self):
        calls = self.push(self.project)
        for step in ("commit", "tag"):
            (env,) = [env for args, env in calls if args[0] == step]
            with self.subTest(step=step):
                self.assertEqual([env[k] for k in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME",
                                                   "GIT_COMMITTER_EMAIL")],
                                 ["Administrator", "admin@example.test"] * 2)

    def test_refuses_a_push_address_outside_gitlab_url(self):
        for url in ("https://other.example.test/x.git", "http://gitlab.example.test/x.git",
                    "https://gitlab.example.test.other.test/x.git"):
            with self.subTest(url=url), self.assertRaisesRegex(gs.SetupError, "push address"):
                self.push(dict(self.project, http_url_to_repo=url))

    def test_git_runs_without_hooks(self):
        with mock.patch.object(gs.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")) as run:
            gs.git(Path("."), "status")
        self.assertEqual(run.call_args.args[0][:4], ["git", "-c", "core.hooksPath=/dev/null", "status"])

    def test_the_token_never_follows_a_redirect(self):
        self.assertIsNone(gs._NoRedirect().redirect_request(None, None, 302, "Found", {}, "https://other.test/"))


class Main(unittest.TestCase):
    def run_main(self, *argv, env=None):
        config = tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False)
        config.write(f'group = "{GROUP}"\n')
        config.close()
        self.addCleanup(os.unlink, config.name)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(gs, "terraform_outputs", lambda: OUTPUTS), \
                mock.patch.object(gs, "az_account", lambda: ACCOUNT), \
                mock.patch.dict(os.environ, env or {}, clear=False), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = gs.main(["--config", config.name, *argv])
        return code, out.getvalue(), err.getvalue()

    def test_check_prints_no_ids_or_host(self):
        code, out, _ = self.run_main("check")
        self.assertEqual(code, 0)
        for secret in (TENANT, SUBSCRIPTION, PLAN_ID, APPLY_ID, "gitlab.example.test"):
            self.assertNotIn(secret, out)

    def test_the_token_leaves_the_environment_before_anything_runs(self):
        seen = []
        with mock.patch.dict(os.environ, {"GITLAB_TOKEN": ADMIN_TOKEN}), \
                mock.patch.object(gs, "terraform_outputs", lambda: seen.append(os.environ.get("GITLAB_TOKEN")) or OUTPUTS), \
                mock.patch.object(gs, "az_account", lambda: ACCOUNT), quiet():
            gs.main(["--config", str(HERE / "config.example.toml"), "check"])
        self.assertEqual(seen, [None])

    def test_cert_needs_no_token_and_no_service_principals(self):
        config = tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False)
        config.write(f'group = "{GROUP}"\nrunner_identity = "certificate"\n')
        config.close()
        self.addCleanup(os.unlink, config.name)
        outputs = {k: v for k, v in OUTPUTS.items() if k != "runner_sp_client_ids"}
        out = io.StringIO()
        with mock.patch.object(gs, "terraform_outputs", lambda: outputs), \
                mock.patch.object(gs, "az_account", lambda: ACCOUNT), \
                mock.patch.object(gs, "make_certificate", lambda p, key: f"entry {key} {p['runner_vms'][key]}"), \
                mock.patch.dict(os.environ, {}, clear=False), contextlib.redirect_stdout(out):
            os.environ.pop("GITLAB_TOKEN", None)
            code = gs.main(["--config", config.name, "cert", "apply"])
        self.assertEqual((code, out.getvalue()), (0, "entry apply vm-apply\n"))

    def test_gitlab_commands_need_the_token(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GITLAB_TOKEN", None)
            code, _, err = self.run_main("verify")
        self.assertEqual(code, 1)
        self.assertIn("GITLAB_TOKEN", err)


class VmScript(unittest.TestCase):
    TOKEN = "glrt-fake-token-for-the-vm-test"
    STUB = ('#!/bin/sh\nprintf "%s\\n" "$@" > "$RUNNER_DIR/args"\n'
            'echo "token=${CI_SERVER_TOKEN:-unset} runner_token=${RUNNER_TOKEN:-unset}" > "$RUNNER_DIR/env"\n'
            'for a in "$@"; do last=$a; done\n'
            'printf \'[[runners]]\\n  name = "%s"\\n  id = 1\\n\' "$last" >> "$RUNNER_DIR/config.toml"\n')

    def run_script(self, **env):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "bin").mkdir()
        stub = root / "bin" / "gitlab-runner"
        stub.write_text(self.STUB)
        stub.chmod(0o755)
        base = {"PATH": f"{root / 'bin'}:/usr/bin:/bin", "RUNNER_DIR": str(root), "RUNNER_TOKEN": self.TOKEN,
                "GITLAB_URL": "https://gitlab.example.test"}
        proc = subprocess.run(["sh", str(gs.VM_SCRIPT)], env={**base, **env}, capture_output=True, text=True)
        args = (root / "args").read_text().split("\n") if (root / "args").exists() else []
        seen = (root / "env").read_text().strip() if (root / "env").exists() else ""
        return proc, args, seen, root

    def test_managed_identity(self):
        proc, args, seen, _ = self.run_script(RUNNER_NAME="plan", AZURE_MODE="managed", CLIENT_ID=PLAN_ID, TENANT_ID=TENANT)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("ARM_USE_MSI=true", args)
        self.assertIn(f"ARM_CLIENT_ID={PLAN_ID}", args)
        self.assertNotIn("--docker-volumes", args)
        self.assertEqual(args[args.index("--description") + 1], "plan")
        self.assertEqual(seen, f"token={self.TOKEN} runner_token=unset")
        self.assertNotIn(self.TOKEN, proc.stdout + proc.stderr + "\n".join(args))

    def test_certificate_mounts_only_its_own_folder(self):
        proc, args, _, root = self.run_script(RUNNER_NAME="apply", AZURE_MODE="certificate", CLIENT_ID=APPLY_ID,
                                              TENANT_ID=TENANT)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("client.pfx is missing", proc.stderr)
        self.assertEqual(args, [])
        (root / "azure" / "apply").mkdir(parents=True)
        (root / "azure" / "apply" / "client.pfx").write_text("")
        proc = subprocess.run(["sh", str(gs.VM_SCRIPT)], capture_output=True, text=True, env={
            "PATH": f"{root / 'bin'}:/usr/bin:/bin", "RUNNER_DIR": str(root), "RUNNER_TOKEN": self.TOKEN,
            "GITLAB_URL": "https://gitlab.example.test", "RUNNER_NAME": "apply", "AZURE_MODE": "certificate",
            "CLIENT_ID": APPLY_ID, "TENANT_ID": TENANT})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        args = (root / "args").read_text().split("\n")
        self.assertEqual(args[args.index("--docker-volumes") + 1], f"{root}/azure/apply:/run/secrets/azure:ro")
        self.assertIn("ARM_CLIENT_CERTIFICATE_PATH=/run/secrets/azure/client.pfx", args)

    def test_ci_has_no_azure_settings(self):
        proc, args, _, _ = self.run_script(RUNNER_NAME="ci", AZURE_MODE="none")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse(any(a.startswith("ARM_") for a in args))
        self.assertNotIn("--docker-volumes", args)

    def test_invalid_combinations_are_refused(self):
        for name, mode in (("plan", "none"), ("apply", "none"), ("ci", "managed"), ("other", "none"), ("plan", "msi")):
            proc, args, _, _ = self.run_script(RUNNER_NAME=name, AZURE_MODE=mode, CLIENT_ID=PLAN_ID, TENANT_ID=TENANT)
            with self.subTest(name=name, mode=mode):
                self.assertEqual(proc.returncode, 2)
                self.assertEqual(args, [])

    def test_a_second_registration_is_refused(self):
        _, _, _, root = self.run_script(RUNNER_NAME="ci", AZURE_MODE="none")
        (root / "args").unlink()
        proc = subprocess.run(["sh", str(gs.VM_SCRIPT)], capture_output=True, text=True, env={
            "PATH": f"{root / 'bin'}:/usr/bin:/bin", "RUNNER_DIR": str(root), "RUNNER_TOKEN": self.TOKEN,
            "GITLAB_URL": "https://gitlab.example.test", "RUNNER_NAME": "ci", "AZURE_MODE": "none"})
        self.assertEqual(proc.returncode, 1)
        self.assertIn("already registered", proc.stderr)
        self.assertFalse((root / "args").exists())


if __name__ == "__main__":
    unittest.main()
