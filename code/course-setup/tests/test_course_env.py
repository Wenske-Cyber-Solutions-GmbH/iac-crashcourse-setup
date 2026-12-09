"""setup/course.env: one settings file for the shell and Python scripts."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from harness import COURSE_SETTINGS, GITLAB, REPO

LOADER = REPO / "setup" / "course_env.sh"
EXAMPLE = REPO / "setup" / "course.env.example"
GENERATOR = REPO / "setup" / "lab5" / "generate_stacks.py"
LOAD_RENDER = REPO / "checks" / "render_load_test.py"
GROUPS = ("COURSE_GROUP", "COURSE_INTERNAL_GROUP", "TEMPLATE_GROUP")


def clean_env(**extra):
    env = {k: v for k, v in os.environ.items() if k not in COURSE_SETTINGS}
    env.update(extra)
    return env


class CourseEnvTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def env_file(self, text):
        path = self.dir / "course.env"
        path.write_text(text)
        return path

    def shell(self, env_file, command, **extra):
        script = f'source "{LOADER}"; {command}'
        return subprocess.run(["bash", "-c", script], env=clean_env(COURSE_ENV=str(env_file), **extra),
                              capture_output=True, text=True, check=True).stdout

    def test_shell_loader_exports_file_values(self):
        env_file = self.env_file('# comment\nCOURSE_GROUP=demo-course\nTEMPLATE_GROUP="demo-template"\n')
        out = self.shell(env_file, 'bash -c \'echo "$COURSE_GROUP $TEMPLATE_GROUP"\'')
        self.assertEqual(out.strip(), "demo-course demo-template")

    def test_shell_value_wins_over_file(self):
        env_file = self.env_file("COURSE_GROUP=from-file\n")
        out = self.shell(env_file, 'echo "$COURSE_GROUP"', COURSE_GROUP="from-shell")
        self.assertEqual(out.strip(), "from-shell")

    def test_shell_loader_never_executes_lines(self):
        marker = self.dir / "executed"
        env_file = self.env_file(f"touch {marker}\nCOURSE_GROUP=$(touch {marker})\n")
        out = self.shell(env_file, 'echo "$COURSE_GROUP"')
        self.assertFalse(marker.exists())
        self.assertEqual(out.strip(), f"$(touch {marker})")

    def test_example_names_every_setting(self):
        keys = {line.split("=", 1)[0] for line in EXAMPLE.read_text().splitlines() if "=" in line and not line.startswith("#")}
        for key in ("AZ_SUBSCRIPTION", "AZ_TENANT_ID", "GITLAB_URL", "GITLAB_VM_RG", "GITLAB_VM_NAME", "RUNNER_VM_RG",
                    "PLAN_VM_NAME", "APPLY_VM_NAME", *GROUPS, "TF_VAR_subscription_id", "TF_VAR_plan_sp_display_name",
                    "TF_VAR_apply_sp_display_name"):
            self.assertIn(key, keys)

    def test_course_env_is_git_ignored(self):
        self.assertIn("setup/course.env", (REPO / ".gitignore").read_text().splitlines())

    def render_projects(self, env):
        out = self.dir / "projects.rb"
        return subprocess.run([sys.executable, str(GITLAB / "render.py"), "projects", "--participants", "00",
                               "--out", str(out)], env=env, capture_output=True, text=True), out

    def test_render_uses_groups_from_the_file(self):
        env_file = self.env_file("COURSE_GROUP=demo-course\nCOURSE_INTERNAL_GROUP=demo-internal\n"
                                 "TEMPLATE_GROUP=demo-template\n")
        result, out = self.render_projects(clean_env(COURSE_ENV=str(env_file)))
        self.assertEqual(result.returncode, 0, result.stderr)
        text = out.read_text()
        self.assertIn("COURSE_GROUP = 'demo-course'", text)
        self.assertIn("COURSE_INTERNAL_GROUP = 'demo-internal'", text)
        self.assertIn("TEMPLATE_PROJECT = 'demo-template' + '/azure-infra'", text)
        self.assertNotIn("iac-course", text)
        self.assertNotIn("iac-template", text)

    def test_render_refuses_a_missing_group(self):
        result, out = self.render_projects(clean_env(COURSE_ENV=os.devnull))
        self.assertEqual(result.returncode, 1)
        self.assertIn("COURSE_GROUP is not set", result.stderr)
        self.assertFalse(out.exists())

    def test_render_refuses_a_group_that_is_not_one_path(self):
        for bad in ("a/b", "x' + `id` + '", "-lead", "a b"):
            with self.subTest(bad=bad):
                result, _ = self.render_projects(clean_env(COURSE_ENV=os.devnull, COURSE_GROUP=bad,
                                                           COURSE_INTERNAL_GROUP="ok"))
                self.assertEqual(result.returncode, 1)
                self.assertIn("one top-level group path", result.stderr)

    def test_load_test_uses_the_course_group(self):
        out = self.dir / "load.rb"
        result = subprocess.run([sys.executable, str(LOAD_RENDER), "--mode", "report", "--participants", "01",
                                 "--out", str(out)], env=clean_env(COURSE_ENV=os.devnull, COURSE_GROUP="demo-course"),
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PROJECT_PATH = 'demo-course' + '/azure-infra-course'", out.read_text())

    def test_generator_uses_the_template_group(self):
        groups = self.dir / "groups.json"
        groups.write_text(json.dumps({"00": "rg-course-00"}))
        repo = self.dir / "repo"
        repo.mkdir()
        args = [sys.executable, str(GENERATOR), "--groups", str(groups), "--tag", "v1.0.0", "--repo", str(repo)]
        result = subprocess.run(args, env=clean_env(COURSE_ENV=os.devnull, TEMPLATE_GROUP="demo-template"),
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("$CI_SERVER_FQDN/demo-template/opentofu-pipeline/validate-plan-apply@v1.0.0",
                      (repo / ".gitlab-ci.yml").read_text())
        missing = subprocess.run(args, env=clean_env(COURSE_ENV=os.devnull), capture_output=True, text=True)
        self.assertEqual(missing.returncode, 1)
        self.assertIn("TEMPLATE_GROUP is not set", missing.stderr)


if __name__ == "__main__":
    unittest.main()
