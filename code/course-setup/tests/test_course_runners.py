"""Behaviour of setup/runners against local stubs and the fake GitLab."""
import json
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from harness import (GITLAB, REPO, RUNNERS, FakeGitLabCase, az_calls, make_stub_bin, needs_ruby, sha256,
                     stub_env)

TOKEN = "glrt-TESTONLYnotarealtoken_123"
PLAN_CLIENT = "11111111-1111-4111-8111-111111111111"
APPLY_CLIENT = "22222222-2222-4222-8222-222222222222"
TENANT = "00000000-0000-4000-8000-000000000000"
URL = "https://gitlab.example.invalid"
ETC = "/etc/gitlab-runner"
PLAN_VOLUMES = [f"{ETC}/azure/plan:/run/secrets/azure:ro", f"{ETC}/tflint-plugins:/opt/tflint-plugins:ro"]
APPLY_VOLUMES = [f"{ETC}/azure/apply:/run/secrets/azure:ro"]
RULESET = "github.com/terraform-linters/tflint-ruleset-azurerm/0.33.0/tflint-ruleset-azurerm"
SIBLINGS = REPO.parent
VM_SHELL = shutil.which("dash") or "/bin/sh"


def run_env(directory, bin_dir, **extra):
    env = stub_env(directory, bin_dir, RUNNER_VM_RG="rg-runner-fake", RUNNER_VM_NAME="vm-runner-fake",
                   GITLAB_VM_RG="rg-gitlab-fake", GITLAB_VM_NAME="vm-gitlab-fake", AZ_SUBSCRIPTION="sub-fake",
                   AZ_TENANT_ID=TENANT, GITLAB_URL=URL)
    env.update(extra)
    return env


class RegisterWrapperTests(unittest.TestCase):
    """P1-C1: the runner token never reaches an argument list, a file or the output."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.bin = make_stub_bin(self.dir, ("az", "sleep"))

    def register(self, args, token=TOKEN + "\n", config=None, **env):
        (self.dir / "az_config.json").write_text(json.dumps(config or {}))
        for leftover in ("rc_state.json", "az_calls.jsonl"):
            (self.dir / leftover).unlink(missing_ok=True)
        result = subprocess.run(["bash", str(RUNNERS / "register_course_runner.sh"), *args], input=token,
                                env=run_env(self.dir, self.bin, **env), capture_output=True, text=True, timeout=120)
        result.calls = [c for c in az_calls(self.dir) if c["cmd"] == "run-command"]
        result.verbs = [c["verb"] + ("+view" if "--expand" in c["args"] else "") for c in result.calls]
        return result

    def test_token_goes_through_stdin_as_protected_parameter(self):
        for key, client in (("course-plan", PLAN_CLIENT), ("course-apply", APPLY_CLIENT)):
            with self.subTest(key):
                result = self.register([key, client])
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.verbs, ["show", "create", "show+view", "delete", "show"])
                create = [c for c in result.calls if c["verb"] == "create"][0]
                self.assertIn(f"register-iac-{key}", create["args"])
                self.assertIn("RUNNER_TOKEN=@-", create["args"])
                self.assertEqual(create["protected"],
                                 {"RUNNER_TOKEN": {"source": "stdin", "sha256": sha256(TOKEN)}})
                everything = json.dumps(az_calls(self.dir)) + result.stdout + result.stderr
                self.assertNotIn(TOKEN, everything)
                self.assertNotIn("TESTONLY", everything)
                params = json.loads((self.dir / f"register-iac-{key}.params.json").read_text())
                self.assertEqual(params, {"RUNNER_KEY": key, "CLIENT_ID": client, "TENANT_ID": TENANT,
                                          "GITLAB_URL": URL})
                script = (self.dir / f"register-iac-{key}.sh").read_text()
                self.assertEqual(script, (RUNNERS / "register_on_vm.sh").read_text()
                                 + (RUNNERS / "readback_on_vm.sh").read_text())

    def test_no_token_file_is_left_behind(self):
        result = self.register(["course-plan", PLAN_CLIENT])
        self.assertEqual(result.returncode, 0, result.stderr)
        for path in (self.dir / "home").rglob("*"):
            if path.is_file():
                self.assertNotIn("TESTONLY", path.read_text(errors="ignore"), str(path))

    def test_bad_input_runs_nothing(self):
        cases = {
            "unknown key": (["plan", PLAN_CLIENT], {}, TOKEN),
            "template key": (["course-ci", PLAN_CLIENT], {}, TOKEN),
            "no key": ([], {}, TOKEN),
            "client not a guid": (["course-plan", "plan"], {}, TOKEN),
            "client upper case": (["course-plan", "AAAAAAAA-1111-4111-8111-111111111111"], {}, TOKEN),
            "extra argument": (["course-plan", PLAN_CLIENT, "x"], {}, TOKEN),
            "tenant missing": (["course-plan", PLAN_CLIENT], {"AZ_TENANT_ID": ""}, TOKEN),
            "url not https": (["course-plan", PLAN_CLIENT], {"GITLAB_URL": "http://gitlab.example.invalid"}, TOKEN),
            "url with path": (["course-plan", PLAN_CLIENT], {"GITLAB_URL": URL + "/x"}, TOKEN),
            "not a runner token": (["course-plan", PLAN_CLIENT], {}, "glpat-abc"),
            "empty token": (["course-plan", PLAN_CLIENT], {}, ""),
            "token with space": (["course-plan", PLAN_CLIENT], {}, "glrt-a b"),
            "runner vm missing": (["course-plan", PLAN_CLIENT], {"RUNNER_VM_NAME": ""}, TOKEN),
        }
        for label, (args, env, token) in cases.items():
            with self.subTest(label):
                result = self.register(args, token=token + "\n", **env)
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertEqual(result.calls, [])
                self.assertNotIn("TESTONLY", result.stdout + result.stderr)

    def test_leftover_run_command_stops_before_create(self):
        result = self.register(["course-apply", APPLY_CLIENT], config={"leftover": True})
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.verbs, ["show"])

    def test_failed_run_on_the_vm_fails_and_still_deletes(self):
        view = {"executionState": "Failed", "exitCode": 1, "output": "", "error": "ERROR: iac-course-plan is already registered"}
        result = self.register(["course-plan", PLAN_CLIENT], config={"instance_view": view})
        self.assertEqual(result.returncode, 1)
        self.assertIn("delete", result.verbs)
        self.assertIn("already registered", result.stdout)


class VmCase(unittest.TestCase):
    """Runs a VM-side script on a copy whose /etc/gitlab-runner points into a temp dir."""

    TEMPLATE_RUNNER = ('concurrent = 4\n\n[[runners]]\n  name = "iac-plan"\n  id = 5\n  token = "glrt-TEMPLATESECRET"\n'
                       '  executor = "docker"\n  environment = ["ARM_CLIENT_ID=' + PLAN_CLIENT + '", '
                       '"HTTPS_PROXY=http://user:proxypass@proxy.example.invalid"]\n'
                       '  [runners.docker]\n    privileged = false\n'
                       '    volumes = ["/etc/gitlab-runner/azure/plan:/run/secrets/azure:ro"]\n')

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.vm = self.dir / "vm"
        self.vm.mkdir()
        self.etc = self.vm / "etc-gitlab-runner"
        (self.etc / "azure" / "plan").mkdir(parents=True)
        (self.etc / "azure" / "apply").mkdir(parents=True)
        (self.etc / "azure" / "plan" / "client.pfx").write_text("pfx")
        (self.etc / "azure" / "apply" / "client.pfx").write_text("pfx")
        plugin = self.etc / "tflint-plugins" / RULESET
        plugin.parent.mkdir(parents=True)
        plugin.write_text("#!/bin/sh\n")
        plugin.chmod(0o755)
        (self.etc / "config.toml").write_text(self.TEMPLATE_RUNNER.replace("/etc/gitlab-runner", str(self.etc)))
        self.bin = make_stub_bin(self.vm, ("gitlab-runner", "curl", "sha256sum", "uname", "chown"))

    def script(self, *names):
        text = "".join((RUNNERS / name).read_text() for name in names)
        path = self.vm / "script.sh"
        path.write_text(text.replace(ETC, str(self.etc)))
        return path

    def run_vm(self, names, **env):
        base = {"PATH": f"{self.bin}:{Path(sys.executable).parent}:/usr/bin:/bin", "VM_STUB_DIR": str(self.vm),
                "RUNNER_STUB_CONFIG": str(self.etc / "config.toml"), "TMPDIR": str(self.vm), "LC_ALL": "C"}
        base.update(env)
        # Ubuntu's /bin/sh is dash; use it where it exists so POSIX-only slips show up here.
        return subprocess.run([VM_SHELL, str(self.script(*names))], env=base, capture_output=True, text=True,
                              timeout=60)

    def calls(self, name):
        log = self.vm / f"{name}.jsonl"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


class VmRegisterTests(VmCase):
    def register(self, key="course-plan", **env):
        params = {"RUNNER_KEY": key, "CLIENT_ID": PLAN_CLIENT if key == "course-plan" else APPLY_CLIENT,
                  "TENANT_ID": TENANT, "GITLAB_URL": URL, "RUNNER_TOKEN": TOKEN, "RUNNER_STUB_ID": "41"}
        params.update(env)
        params = {k: v for k, v in params.items() if v is not None}
        return self.run_vm(("register_on_vm.sh", "readback_on_vm.sh"), **params)

    def flag_values(self, args, flag):
        return [args[i + 1] for i, arg in enumerate(args[:-1]) if arg == flag]

    def test_plan_runner_gets_plan_certificate_and_ruleset_only(self):
        result = self.register()
        self.assertEqual(result.returncode, 0, result.stderr)
        (call,) = self.calls("gitlab_runner")
        args = call["args"]
        self.assertEqual(self.flag_values(args, "--description"), ["iac-course-plan"])
        self.assertEqual(self.flag_values(args, "--docker-volumes"),
                         [v.replace(ETC, str(self.etc)) for v in PLAN_VOLUMES])
        self.assertEqual(sorted(self.flag_values(args, "--env")),
                         sorted([f"ARM_CLIENT_ID={PLAN_CLIENT}", f"ARM_TENANT_ID={TENANT}",
                                 "ARM_CLIENT_CERTIFICATE_PATH=/run/secrets/azure/client.pfx",
                                 "TFLINT_PLUGIN_DIR=/opt/tflint-plugins"]))
        self.assertEqual(self.flag_values(args, "--docker-pull-policy"), ["if-not-present"])
        self.assertIn("--docker-disable-cache", args)
        self.assertEqual(self.flag_values(args, "--url"), [URL])
        self.assertEqual(call["token_sha256"], sha256(TOKEN), "token reaches gitlab-runner via CI_SERVER_TOKEN")
        self.assertNotIn(TOKEN, json.dumps(args))
        self.assertIn('RUNNER {', result.stdout)
        self.assertIn('"name": "iac-course-plan"', result.stdout)

    def test_apply_runner_gets_apply_certificate_and_nothing_else(self):
        result = self.register("course-apply")
        self.assertEqual(result.returncode, 0, result.stderr)
        (call,) = self.calls("gitlab_runner")
        self.assertEqual(self.flag_values(call["args"], "--description"), ["iac-course-apply"])
        self.assertEqual(self.flag_values(call["args"], "--docker-volumes"),
                         [v.replace(ETC, str(self.etc)) for v in APPLY_VOLUMES])
        self.assertNotIn("TFLINT_PLUGIN_DIR=/opt/tflint-plugins", call["args"])
        self.assertIn("--docker-disable-cache", call["args"])

    def test_output_never_shows_a_token(self):
        result = self.register(RUNNER_STUB_ECHO_TOKEN="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        output = result.stdout + result.stderr
        for secret in (TOKEN, "TESTONLY", "glrt-TEMPLATESECRET", "TEMPLATESECRET", "proxypass"):
            self.assertNotIn(secret, output)
        self.assertIn("glrt-<withheld>", output)
        self.assertIn("TESTONLY", (self.etc / "config.toml").read_text(), "the token is in config.toml, as needed")

    def test_existing_name_is_refused(self):
        for key, name in (("course-plan", "iac-course-plan"), ("course-apply", "iac-course-apply")):
            with self.subTest(key):
                config = self.etc / "config.toml"
                original = config.read_text()
                config.write_text(original + f'\n[[runners]]\n  name = "{name}"\n  id = 9\n  token = "glrt-OLD"\n')
                result = self.register(key)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("already registered", result.stderr)
                self.assertEqual(self.calls("gitlab_runner"), [])
                self.assertNotIn("glrt-OLD", result.stdout + result.stderr)
                config.write_text(original)

    def test_similar_names_do_not_block(self):
        config = self.etc / "config.toml"
        config.write_text(config.read_text() + '\n[[runners]]\n  name = "iac-course-plan-old"\n  id = 9\n'
                          '\n[[runners]]\n  name = "IAC-COURSE-PLAN"\n  id = 10\n')
        result = self.register()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.calls("gitlab_runner")), 1)

    def test_unreadable_or_missing_config_stops(self):
        for label in ("garbage", "missing"):
            with self.subTest(label):
                config = self.etc / "config.toml"
                if label == "garbage":
                    config.write_text("[[runners]\nname = \n")
                else:
                    config.unlink()
                result = self.register()
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertEqual(self.calls("gitlab_runner"), [])
                config.write_text(self.TEMPLATE_RUNNER.replace(ETC, str(self.etc)))

    def test_bad_parameters_stop_before_anything(self):
        cases = {
            "unknown key": ({"RUNNER_KEY": "plan"}, 2),
            "template key": ({"RUNNER_KEY": "apply"}, 2),
            "no key": ({"RUNNER_KEY": None}, 2),
            "client": ({"CLIENT_ID": "abc"}, 2),
            "tenant": ({"TENANT_ID": TENANT + "0"}, 2),
            "url": ({"GITLAB_URL": "http://x.example.invalid"}, 2),
            "url with user": ({"GITLAB_URL": "https://u@x.example.invalid"}, 2),
            "no token": ({"RUNNER_TOKEN": None}, 1),
            "personal token": ({"RUNNER_TOKEN": "glpat-abc"}, 1),
            "bare prefix": ({"RUNNER_TOKEN": "glrt-"}, 1),
            "token with shell characters": ({"RUNNER_TOKEN": "glrt-a;b"}, 1),
        }
        for label, (env, code) in cases.items():
            with self.subTest(label):
                result = self.register(**env)
                self.assertEqual(result.returncode, code, result.stdout + result.stderr)
                self.assertEqual(self.calls("gitlab_runner"), [])

    def test_missing_certificate_or_ruleset_stops(self):
        cases = (("course-plan", self.etc / "azure" / "plan" / "client.pfx"),
                 ("course-apply", self.etc / "azure" / "apply" / "client.pfx"),
                 ("course-plan", self.etc / "tflint-plugins" / RULESET))
        for key, path in cases:
            with self.subTest(str(path.relative_to(self.etc))):
                content = path.read_text()
                path.unlink()
                result = self.register(key)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertEqual(self.calls("gitlab_runner"), [])
                path.write_text(content)
                path.chmod(0o755)

    def test_apply_runner_does_not_need_the_ruleset(self):
        (self.etc / "tflint-plugins" / RULESET).unlink()
        result = self.register("course-apply")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_gitlab_runner_without_token_variable_is_not_used(self):
        for label, help_text in (("no CI_SERVER_TOKEN", "--token value  Runner token\n--docker-pull-policy value\n"
                                                        "--docker-disable-cache"),
                                 ("no pull policy flag", "--token value  Runner token [$CI_SERVER_TOKEN]\n"
                                                         "--docker-disable-cache"),
                                 ("no disable-cache flag", "--token value  Runner token [$CI_SERVER_TOKEN]\n"
                                                           "--docker-pull-policy value")):
            with self.subTest(label):
                result = self.register(RUNNER_STUB_HELP=help_text)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(self.calls("gitlab_runner"), [])

    def test_failed_registration_fails(self):
        result = self.register(RUNNER_STUB_EXIT="1")
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("registered iac-course-plan", result.stdout)
        self.assertNotIn("TESTONLY", result.stdout + result.stderr)


class ReadbackTests(VmCase):
    def test_prints_only_safe_fields(self):
        result = self.run_vm(("readback_on_vm.sh",))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("BEGIN runners=1 concurrent=4", result.stdout)
        self.assertIn("END runners=1", result.stdout)
        row = json.loads([line for line in result.stdout.splitlines() if line.startswith("RUNNER ")][0][7:])
        self.assertEqual(row["name"], "iac-plan")
        self.assertEqual(row["id"], 5)
        self.assertEqual(row["environment"], {"ARM_CLIENT_ID": PLAN_CLIENT, "HTTPS_PROXY": "<withheld>"})
        self.assertNotIn("token", row)
        for secret in ("TEMPLATESECRET", "glrt-", "proxypass"):
            self.assertNotIn(secret, result.stdout + result.stderr)

    def test_token_like_values_are_withheld_everywhere(self):
        config = self.etc / "config.toml"
        config.write_text(config.read_text() + '\n[[runners]]\n  name = "glrt-PASTEDBYMISTAKE"\n  id = 6\n'
                          '  environment = ["ARM_CLIENT_ID=glrt-ALSOPASTED"]\n')
        result = self.run_vm(("readback_on_vm.sh",))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("PASTED", result.stdout + result.stderr)
        self.assertIn("END runners=2", result.stdout)

    def test_unreadable_config_fails(self):
        (self.etc / "config.toml").write_text("not = [toml")
        result = self.run_vm(("readback_on_vm.sh",))
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("BEGIN", result.stdout)


PLAN_MOUNTS = [f"{ETC}/azure/plan:/run/secrets/azure:ro", "/cache"]
APPLY_MOUNTS = [f"{ETC}/azure/apply:/run/secrets/azure:ro", "/cache"]


def runner_row(name, runner_id, client, volumes, **overrides):
    env = {"ARM_CLIENT_ID": client, "ARM_TENANT_ID": TENANT,
           "ARM_CLIENT_CERTIFICATE_PATH": "/run/secrets/azure/client.pfx"}
    row = {"name": name, "id": runner_id, "executor": "docker", "pull_policy": [], "privileged": False,
           "volumes": list(volumes), "environment": env, "limit": None, "request_concurrency": None}
    row.update(overrides)
    return row


def plan_rows():
    return [runner_row("plan", 4, PLAN_CLIENT, PLAN_MOUNTS), runner_row("ci", 6, PLAN_CLIENT, ["/cache"])]


def apply_rows():
    return [runner_row("apply", 5, APPLY_CLIENT, APPLY_MOUNTS)]


def readback_view(rows, concurrent=4, begin=None, end=None, state="Succeeded", code=0):
    lines = [begin or f"BEGIN runners={len(rows)} concurrent={concurrent}"]
    lines += ["RUNNER " + json.dumps(row) for row in rows]
    lines.append(end or f"END runners={len(rows)}")
    return {"executionState": state, "exitCode": code, "output": "\n".join(lines), "error": ""}


def good_views():
    return {"plan": readback_view(plan_rows(), 4), "apply": readback_view(apply_rows(), 2)}


class CheckRunnerConfigTests(unittest.TestCase):
    """The config.toml side: each VM holds only its own runner and key."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def check(self, views):
        for role, view in views.items():
            (self.dir / f"{role}.json").write_text(json.dumps(view))
        ids = self.dir / "ids"
        ids.unlink(missing_ok=True)
        result = subprocess.run([sys.executable, str(RUNNERS / "check_runner_config.py"),
                                 "--plan", str(self.dir / "plan.json"), "--apply", str(self.dir / "apply.json"),
                                 "--ids", str(ids)], capture_output=True, text=True, timeout=30)
        result.ids = ids.read_text() if ids.exists() else None
        return result

    def test_expected_entries_pass_and_give_the_ids(self):
        result = self.check(good_views())
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(result.ids, "4 5\n")
        self.assertIn("plan VM: concurrent=4", result.stdout)

    @staticmethod
    def managed_views(**plan_changes):
        def managed(row):
            env = {"ARM_CLIENT_ID": row["environment"]["ARM_CLIENT_ID"], "ARM_TENANT_ID": TENANT,
                   "ARM_USE_MSI": "<withheld>"}
            return dict(row, volumes=["/cache"], environment=env)
        plan = [managed(row) for row in plan_rows()]
        plan[0].update(plan_changes)
        return {"plan": readback_view(plan, 4), "apply": readback_view([managed(r) for r in apply_rows()], 2)}

    def test_managed_identity_runners_pass(self):
        result = self.check(self.managed_views())
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(result.ids, "4 5\n")

    def test_managed_identity_runner_with_a_mounted_key_fails(self):
        for volumes in (PLAN_MOUNTS, APPLY_MOUNTS):
            with self.subTest(volumes=volumes):
                self.assertNotEqual(self.check(self.managed_views(volumes=volumes)).returncode, 0)

    def test_mixed_sign_in_fails(self):
        env = {"ARM_CLIENT_ID": PLAN_CLIENT, "ARM_TENANT_ID": TENANT, "ARM_USE_MSI": "<withheld>",
               "ARM_CLIENT_CERTIFICATE_PATH": "/run/secrets/azure/client.pfx"}
        self.assertNotEqual(self.check(self.changed("plan", "plan", environment=env)).returncode, 0)

    @staticmethod
    def changed(role, name, **changes):
        rows = plan_rows() if role == "plan" else apply_rows()
        for row in rows:
            if row["name"] == name:
                row.update(changes)
        views = good_views()
        views[role] = readback_view(rows, 4 if role == "plan" else 2)
        return views

    @staticmethod
    def extra(role, row):
        views = good_views()
        rows = (plan_rows() if role == "plan" else apply_rows()) + [row]
        views[role] = readback_view(rows, 4 if role == "plan" else 2)
        return views

    def test_every_deviation_fails(self):
        plan_env = plan_rows()[0]["environment"]
        apply_env = apply_rows()[0]["environment"]
        cases = {
            "apply key on the plan VM": self.extra("plan", runner_row("apply", 5, APPLY_CLIENT, APPLY_MOUNTS)),
            "apply key on the plan runner": self.changed("plan", "plan", volumes=APPLY_MOUNTS),
            "apply key also on the plan runner": self.changed("plan", "plan", volumes=PLAN_MOUNTS + APPLY_MOUNTS),
            "plan key on the ci runner": self.changed("plan", "ci", volumes=["/cache", PLAN_MOUNTS[0]]),
            "plan key on the apply VM": self.changed("apply", "apply", volumes=PLAN_MOUNTS),
            "parent folder of the keys": self.changed("plan", "ci", volumes=["/etc/gitlab-runner:/x:ro"]),
            "root folder": self.changed("plan", "ci", volumes=["/:/host:ro"]),
            "double slash": self.changed("plan", "ci", volumes=["/etc//gitlab-runner/azure/apply:/x:ro"]),
            "through ..": self.changed("plan", "ci", volumes=["/etc/gitlab-runner/azure/plan/../apply:/x:ro"]),
            "dot segment": self.changed("plan", "ci", volumes=["/etc/gitlab-runner/./azure:/x:ro"]),
            "leading double slash": self.changed("plan", "ci", volumes=["//etc/gitlab-runner/azure/apply:/x:ro"]),
            "volume withheld": self.changed("plan", "ci", volumes=["<withheld>"]),
            "volume not a string": self.changed("plan", "ci", volumes=[None]),
            "volumes not a list": self.changed("plan", "ci", volumes="cache"),
            "empty host path": self.changed("plan", "ci", volumes=[":/x:ro"]),
            "two entries with one id": self.changed("plan", "ci", id=4),
            "docker socket": self.changed("apply", "apply", volumes=APPLY_MOUNTS + ["/var/run/docker.sock:/s"]),
            "volume twice": self.changed("apply", "apply", volumes=APPLY_MOUNTS + APPLY_MOUNTS[:1]),
            "writable key": self.changed("apply", "apply", volumes=[APPLY_MOUNTS[0][:-3], "/cache"]),
            "missing plan entry": {"plan": readback_view(plan_rows()[1:]), "apply": good_views()["apply"]},
            "two apply entries": self.extra("apply", dict(apply_rows()[0], id=7)),
            "privileged": self.changed("apply", "apply", privileged=True),
            "privileged unknown": self.changed("apply", "apply", privileged=None),
            "shell executor": self.changed("plan", "plan", executor="shell"),
            "id as text": self.changed("plan", "plan", id="4"),
            "id missing": self.changed("apply", "apply", id=None),
            "same id on both VMs": self.changed("apply", "apply", id=4),
            "extra environment": self.changed("apply", "apply", environment=dict(apply_env, EXTRA="1")),
            "other certificate path": self.changed(
                "plan", "plan", environment=dict(plan_env, ARM_CLIENT_CERTIFICATE_PATH="/tmp/x.pfx")),
            "client not a GUID": self.changed("plan", "plan", environment=dict(plan_env, ARM_CLIENT_ID="<withheld>")),
            "same client for both": self.changed("apply", "apply", environment=dict(apply_env, ARM_CLIENT_ID=PLAN_CLIENT)),
            "other tenant": self.changed(
                "apply", "apply", environment=dict(apply_env, ARM_TENANT_ID="33333333-3333-4333-8333-333333333333")),
            "plan concurrent 1": dict(good_views(), plan=readback_view(plan_rows(), 1)),
            "apply concurrent 1": dict(good_views(), apply=readback_view(apply_rows(), 1)),
            "concurrent missing": dict(good_views(), plan=readback_view(plan_rows(), begin="BEGIN runners=2")),
            "concurrent withheld": dict(good_views(), apply=readback_view(apply_rows(), "<withheld>")),
        }
        for label, views in cases.items():
            with self.subTest(label):
                result = self.check(views)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIsNone(result.ids, "no ids for the GitLab check")
                self.assertIn("FAIL ", result.stdout)

    def test_incomplete_or_failed_read_back_fails(self):
        view = good_views()["apply"]
        cases = {
            "cut off": dict(view, output="\n".join(view["output"].splitlines()[1:])),
            "END differs": readback_view(apply_rows(), 2, end="END runners=3"),
            "count differs": readback_view(apply_rows(), begin="BEGIN runners=5 concurrent=2", end="END runners=5"),
            "failed": readback_view(apply_rows(), 2, state="Failed", code=1),
            "succeeded with exit 1": readback_view(apply_rows(), 2, code=1),
            "not an object": [],
        }
        for label, bad in cases.items():
            with self.subTest(label):
                result = self.check(dict(good_views(), apply=bad))
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIsNone(result.ids)


COURSE = "iac-course/azure-infra-course"
TEMPLATE = "iac-template/azure-infra"


def gitlab_world(**changes):
    world = {
        "groups": [{"path": "iac-course"}, {"path": "iac-template"}],
        "projects": [{"path": COURSE, "shared_runners_enabled": False, "group_runners_enabled": False},
                     {"path": TEMPLATE}],
        "users": [], "members": [],
        "runners": [
            {"id": 4, "description": "plan", "tags": ["protected-branch-false"], "access_level": "not_protected",
             "project_paths": [TEMPLATE, COURSE]},
            {"id": 5, "description": "apply", "tags": ["protected-branch-true"], "access_level": "ref_protected",
             "project_paths": [TEMPLATE, COURSE]},
            {"id": 6, "description": "ci", "tags": ["ci"], "project_paths": [TEMPLATE]},
            {"id": 1, "description": "instance-1", "runner_type": "instance_type", "tags": ["protected-branch-false"],
             "locked": False, "active": False},
        ],
    }
    world.update(changes)
    return world


@needs_ruby
class GitLabRunnerCheckTests(FakeGitLabCase):
    """The GitLab side: each config.toml id is the infra runner for that role, enabled for the course project."""

    def script(self, plan="4", apply="5"):
        out = self.dir / "runners.rb"
        result = subprocess.run([sys.executable, str(GITLAB / "render.py"), "runners", "--plan-id", plan,
                                 "--apply-id", apply, "--out", str(out)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return out

    def changed_runner(self, runner_id, **changes):
        world = gitlab_world()
        for runner in world["runners"]:
            if runner["id"] == runner_id:
                runner.update(changes)
        return world

    def test_expected_runners_pass(self):
        run = self.run_script(self.script(), gitlab_world())
        self.assertEqual(run.code, 0, run.out)
        self.assertIn("failures=0", run.lines)
        self.assertTrue(any(line.startswith("runner 5 apply:") and "access=ref_protected" in line
                            for line in run.lines), run.out)

    def test_swapped_ids_fail(self):
        run = self.run_script(self.script("5", "4"), gitlab_world())
        self.assertEqual(run.code, 1)
        fails = "\n".join(run.fails())
        self.assertIn("runner 4 (apply in config.toml)", fails)
        self.assertIn("access not_protected, expected ref_protected", fails)

    def test_every_wrong_attribute_fails(self):
        cases = {
            "apply not protected": self.changed_runner(5, access_level="not_protected"),
            "plan protected": self.changed_runner(4, access_level="ref_protected"),
            "apply untagged jobs": self.changed_runner(5, run_untagged=True),
            "plan not locked": self.changed_runner(4, locked=False),
            "extra tag": self.changed_runner(5, tags=["protected-branch-true", "protected-branch-false"]),
            "old tag": self.changed_runner(4, tags=["tf-plan"]),
            "no manager yet": self.changed_runner(5, managers=0),
            "two managers": self.changed_runner(4, managers=2),
            "group runner": self.changed_runner(5, runner_type="group_type"),
            "not enabled for the course": self.changed_runner(4, project_paths=[TEMPLATE]),
            "also in a third project": dict(
                self.changed_runner(4, project_paths=[TEMPLATE, COURSE, "iac-course/labs"]),
                projects=gitlab_world()["projects"] + [{"path": "iac-course/labs"}]),
            "description": self.changed_runner(4, description="plan-2"),
            "ci runner in the course project": self.changed_runner(6, project_paths=[TEMPLATE, COURSE]),
            "instance runner active": self.changed_runner(1, active=True),
            "runner missing": gitlab_world(runners=[r for r in gitlab_world()["runners"] if r["id"] != 5]),
            "instance runners on": gitlab_world(projects=[{"path": COURSE, "group_runners_enabled": False},
                                                          {"path": TEMPLATE}]),
            "group runners on": gitlab_world(projects=[{"path": COURSE, "shared_runners_enabled": False},
                                                       {"path": TEMPLATE}]),
        }
        for label, world in cases.items():
            with self.subTest(label):
                run = self.run_script(self.script(), world)
                self.assertEqual(run.code, 1, run.out)
                self.assertTrue(run.fails(), run.out)

    def test_render_refuses_bad_ids(self):
        for plan, apply in (("4", "4"), ("0", "5"), ("4x", "5"), ("-1", "5"), ("4", "")):
            with self.subTest((plan, apply)):
                result = subprocess.run([sys.executable, str(GITLAB / "render.py"), "runners", "--plan-id", plan,
                                         "--apply-id", apply, "--out", str(self.dir / "x.rb")],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 1)
                self.assertFalse((self.dir / "x.rb").exists())


class TwoVmWrapperCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.bin = make_stub_bin(self.dir, ("az", "sleep"))

    def run_wrapper(self, name, views):
        (self.dir / "az_config.json").write_text(json.dumps({"instance_views": views}))
        env = run_env(self.dir, self.bin, PLAN_VM_NAME="vm-plan-fake", APPLY_VM_NAME="vm-apply-fake")
        result = subprocess.run(["bash", str(RUNNERS / name)], env=env, capture_output=True, text=True, timeout=120)
        result.calls = [c for c in az_calls(self.dir) if c["cmd"] == "run-command"]
        creates = [c["args"] for c in result.calls if c["verb"] == "create"]
        result.creates = [(a[a.index("--name") + 1], a[a.index("--vm-name") + 1]) for a in creates]
        result.create_args = creates
        return result


class CheckWrapperTests(TwoVmWrapperCase):
    """check_course_runners.sh: both VMs first; the GitLab side gets only their ids."""

    def views(self, **changes):
        views = {"course-runner-readback-plan": good_views()["plan"],
                 "course-runner-readback-apply": good_views()["apply"],
                 "course-runners-check": {"executionState": "Succeeded", "exitCode": 0, "output": "failures=0",
                                          "error": ""}}
        views.update(changes)
        return views

    def test_both_sides_pass(self):
        result = self.run_wrapper("check_course_runners.sh", self.views())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.creates, [("course-runner-readback-plan", "vm-plan-fake"),
                                          ("course-runner-readback-apply", "vm-apply-fake"),
                                          ("course-runners-check", "vm-gitlab-fake")])
        ruby = (self.dir / "course-runners-check.sh").read_text()
        self.assertIn("[4, 'plan', ['protected-branch-false'], 'not_protected']", ruby)
        self.assertIn("[5, 'apply', ['protected-branch-true'], 'ref_protected']", ruby)
        self.assertEqual(sorted(p.name for p in (self.dir / "home").iterdir() if p.name not in (".azure", ".azure-sandbox")), [])

    def test_bad_config_stops_before_gitlab(self):
        bad = readback_view(plan_rows() + [runner_row("apply", 5, APPLY_CLIENT, APPLY_MOUNTS)])
        result = self.run_wrapper("check_course_runners.sh", self.views(**{"course-runner-readback-plan": bad}))
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("course-runners-check", [name for name, _ in result.creates])

    def test_gitlab_side_failure_fails(self):
        bad = {"executionState": "Failed", "exitCode": 1, "output": "FAIL runner 5\nfailures=1", "error": ""}
        result = self.run_wrapper("check_course_runners.sh", self.views(**{"course-runners-check": bad}))
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.creates[-1][0], "course-runners-check")

    def test_failed_read_back_fails(self):
        bad = readback_view(apply_rows(), 2, state="Failed", code=1)
        result = self.run_wrapper("check_course_runners.sh", self.views(**{"course-runner-readback-apply": bad}))
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("course-runners-check", [name for name, _ in result.creates])


class SetConcurrentTests(TwoVmWrapperCase):
    def test_sets_four_on_plan_and_two_on_apply(self):
        ok = {"executionState": "Succeeded", "exitCode": 0, "output": "concurrent = 4", "error": ""}
        result = self.run_wrapper("set_concurrent.sh", {"course-runner-concurrent-plan": ok,
                                                        "course-runner-concurrent-apply": ok})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.creates, [("course-runner-concurrent-plan", "vm-plan-fake"),
                                          ("course-runner-concurrent-apply", "vm-apply-fake")])
        self.assertIn("CONCURRENT=4", result.create_args[0])
        self.assertIn("CONCURRENT=2", result.create_args[1])

    def test_failure_on_plan_stops_before_apply(self):
        bad = {"executionState": "Failed", "exitCode": 1, "output": "", "error": "no concurrent line"}
        result = self.run_wrapper("set_concurrent.sh", {"course-runner-concurrent-plan": bad})
        self.assertEqual(result.returncode, 1)
        self.assertEqual([name for name, _ in result.creates], ["course-runner-concurrent-plan"])


class SetConcurrentOnVmTests(VmCase):
    def test_replaces_only_the_concurrent_line(self):
        config = self.etc / "config.toml"
        before = config.read_text()
        result = self.run_vm(("set_concurrent_on_vm.sh",), CONCURRENT="4")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "concurrent = 4")
        config.write_text(before.replace("concurrent = 4", "concurrent = 1"))
        result = self.run_vm(("set_concurrent_on_vm.sh",), CONCURRENT="2")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(config.read_text(), before.replace("concurrent = 4", "concurrent = 2"))
        self.assertNotIn("TEMPLATESECRET", result.stdout + result.stderr)

    def test_bad_value_or_missing_line_changes_nothing(self):
        config = self.etc / "config.toml"
        before = config.read_text()
        for value in ("", "0", "17", "4; rm -rf /", "x"):
            with self.subTest(value):
                result = self.run_vm(("set_concurrent_on_vm.sh",), CONCURRENT=value)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(config.read_text(), before)
        config.write_text(before.replace("concurrent = 4\n", ""))
        result = self.run_vm(("set_concurrent_on_vm.sh",), CONCURRENT="4")
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("concurrent", config.read_text().split("[[runners]]")[0])


FAKE_TFLINT = """#!/bin/sh
case "$1" in
  --version) echo "TFLint version 0.66.0"; exit 0 ;;
  --init)
    case "${FAKE_TFLINT_MODE:-ok}" in
      fail) echo "Failed to install a plugin; boom"; exit 1 ;;
      unverified) msg="No signing key or attestations found. The plugin signature is not verified" ;;
      nothing) echo 'Installed "azurerm"'; exit 0 ;;
      *) msg="" ;;
    esac
    mkdir -p "$TFLINT_PLUGIN_DIR/github.com/terraform-linters/tflint-ruleset-azurerm/0.33.0"
    printf '#!/bin/sh\\n' > "$TFLINT_PLUGIN_DIR/github.com/terraform-linters/tflint-ruleset-azurerm/0.33.0/tflint-ruleset-azurerm"
    chmod 0777 "$TFLINT_PLUGIN_DIR/github.com/terraform-linters/tflint-ruleset-azurerm/0.33.0/tflint-ruleset-azurerm"
    chmod 0777 "$TFLINT_PLUGIN_DIR/github.com/terraform-linters/tflint-ruleset-azurerm/0.33.0"
    [ -n "$msg" ] && echo "$msg"
    echo 'Installed "azurerm" (source: github.com/terraform-linters/tflint-ruleset-azurerm, version: 0.33.0)'
    exit 0 ;;
esac
exit 2
"""


class InstallRulesetTests(VmCase):
    """T-C2: ruleset installed once, verified, read-only for the jobs."""

    def setUp(self):
        super().setUp()
        import shutil
        shutil.rmtree(self.etc / "tflint-plugins")
        with zipfile.ZipFile(self.vm / "download.zip", "w") as archive:
            info = zipfile.ZipInfo("tflint")
            info.external_attr = 0o755 << 16
            archive.writestr(info, FAKE_TFLINT)

    def install(self, **env):
        return self.run_vm(("install_tflint_ruleset_on_vm.sh",), **env)

    def test_installs_after_checks(self):
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        plugin = self.etc / "tflint-plugins" / RULESET
        self.assertTrue(plugin.is_file())
        self.assertTrue(plugin.stat().st_mode & stat.S_IXUSR)
        for path in (plugin, plugin.parent):
            self.assertFalse(path.stat().st_mode & (stat.S_IWGRP | stat.S_IWOTH), str(path))
        (curl,) = self.calls("curl")
        self.assertIn("https://github.com/terraform-linters/tflint/releases/download/v0.66.0/tflint_linux_amd64.zip",
                      curl["args"])
        (check,) = self.calls("sha256sum")
        self.assertTrue(check["check"].startswith("22be11cadc25cd02401e94c0ccc91aa63467debb8485c2a755d98f4c0a9d1e2e  "))
        self.assertEqual([p.name for p in self.etc.iterdir() if p.name.startswith(".tflint-install")], [])

    def test_every_failed_check_installs_nothing(self):
        cases = {"checksum": {"SHA_STUB_EXIT": "1"}, "download": {"CURL_STUB_EXIT": "22"},
                 "init fails": {"FAKE_TFLINT_MODE": "fail"}, "unverified": {"FAKE_TFLINT_MODE": "unverified"},
                 "nothing installed": {"FAKE_TFLINT_MODE": "nothing"}, "arm host": {"UNAME_STUB": "aarch64"}}
        for label, env in cases.items():
            with self.subTest(label):
                result = self.install(**env)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertFalse((self.etc / "tflint-plugins").exists())
                self.assertEqual([p.name for p in self.etc.iterdir() if p.name.startswith(".tflint-install")], [])

    def test_existing_install_is_kept(self):
        plugin = self.etc / "tflint-plugins" / RULESET
        plugin.parent.mkdir(parents=True)
        plugin.write_text("#!/bin/sh\n")
        plugin.chmod(0o755)
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("already installed", result.stdout)
        self.assertEqual(self.calls("curl"), [])

    def test_unexpected_existing_folder_stops(self):
        (self.etc / "tflint-plugins").mkdir()
        result = self.install()
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.calls("curl"), [])


class ConsistencyTests(unittest.TestCase):
    """The pins in the VM scripts match the course project and the pipeline component."""

    def test_ruleset_version_matches_the_course_project(self):
        hcl = SIBLINGS / "azure-infra-course" / ".tflint.hcl"
        if not hcl.exists():
            self.skipTest("repos/azure-infra-course not checked out next to course-internal")
        version = re.search(r'plugin "azurerm" \{[^}]*version\s*=\s*"([^"]+)"', hcl.read_text()).group(1)
        self.assertIn(f"RULESET_VERSION={version}\n", (RUNNERS / "install_tflint_ruleset_on_vm.sh").read_text())
        self.assertIn(f"tflint-ruleset-azurerm/{version}/tflint-ruleset-azurerm", (RUNNERS / "register_on_vm.sh").read_text())

    def test_tflint_pin_and_image_match_the_component(self):
        component = SIBLINGS / "opentofu-pipeline" / "templates" / "validate-plan-apply.yml"
        if not component.exists():
            self.skipTest("repos/opentofu-pipeline not checked out next to course-internal")
        text = component.read_text()

        def default(name):
            return re.search(rf"^    {name}:\n(?:      .*\n)*?      default: \"?([^\"\n]+)\"?$", text, re.M).group(1)

        install = (RUNNERS / "install_tflint_ruleset_on_vm.sh").read_text()
        self.assertIn(f"TFLINT_VERSION={default('tflint_version')}\n", install)
        self.assertIn(f"TFLINT_SHA256={default('tflint_sha256')}\n", install)
        self.assertIn(f"IMAGE='{default('image')}'", (RUNNERS / "register_on_vm.sh").read_text())


class StaticTests(unittest.TestCase):
    SCRIPTS = ("register_course_runner.sh", "check_course_runners.sh", "install_tflint_ruleset.sh",
               "set_concurrent.sh")
    VM = ("register_on_vm.sh", "readback_on_vm.sh", "install_tflint_ruleset_on_vm.sh", "set_concurrent_on_vm.sh")

    def test_strict_mode_profile_and_syntax(self):
        for name in self.SCRIPTS + ("runner_lib.sh",):
            text = (RUNNERS / name).read_text()
            if name != "runner_lib.sh":
                self.assertIn("set -euo pipefail", text, name)
                self.assertIn('AZURE_CONFIG_DIR="${AZURE_CONFIG_DIR:-$HOME/.azure}"', text, name)
            result = subprocess.run(["bash", "-n", str(RUNNERS / name)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, f"{name}: {result.stderr}")
        for name in self.VM:
            self.assertIn("set -eu", (RUNNERS / name).read_text(), name)
            result = subprocess.run(["sh", "-n", str(RUNNERS / name)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, f"{name}: {result.stderr}")

    def test_no_environment_specific_values(self):
        for path in sorted(RUNNERS.iterdir()):
            text = path.read_text()
            self.assertNotRegex(text, r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", path.name)
            self.assertNotRegex(text, r"cloudapp\.azure\.com|onmicrosoft\.com", path.name)
            self.assertNotRegex(text, r"glrt-[A-Za-z0-9]{8,}", path.name)

    def test_protected_parameters_only_in_the_runner_library(self):
        for path in sorted(RUNNERS.iterdir()) + sorted(GITLAB.iterdir()):
            if path.name == "runner_lib.sh":
                continue
            self.assertNotIn("--protected-parameters", path.read_text(errors="ignore"), path.name)


if __name__ == "__main__":
    unittest.main()
