"""Shared helpers for the setup tests; everything runs against local fakes and stubs."""
import copy
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
GITLAB = REPO / "setup" / "gitlab"
ENTRA = REPO / "setup" / "entra"
RUNNERS = REPO / "setup" / "runners"
FAKES = Path(__file__).resolve().parent / "fakes"
RUBY = shutil.which("ruby")
needs_ruby = unittest.skipUnless(RUBY, "ruby is not on PATH: behavioural tests of the Ruby templates skipped")

# Fixed course settings, so a local setup/course.env never leaks into a test.
COURSE_SETTINGS = {"COURSE_ENV": os.devnull, "COURSE_GROUP": "iac-course",
                   "COURSE_INTERNAL_GROUP": "iac-course-internal", "TEMPLATE_GROUP": "iac-template"}
os.environ.update(COURSE_SETTINGS)

P00 = ("00", "Test Person", "test.person@example.invalid")
P01 = ("01", "Erika Muster", "erika.muster@example.invalid")

ACCOUNT_PROJECTS = ("iac-course/labs", "iac-course/azure-infra-course", "iac-course/state-00",
                    "iac-course/state-01", "iac-template/opentofu-pipeline", "other/secret")
EXPECTED_LEVELS = {
    "iac-course/labs": 20,
    "iac-course/azure-infra-course": 30,
    "iac-course/state-{nn}": 40,
    "iac-template/opentofu-pipeline": 20,
}


def expected_levels(nn):
    return {path.format(nn=nn): level for path, level in EXPECTED_LEVELS.items()}


def accounts_world(**extra):
    world = {
        "groups": [{"path": "iac-course"}, {"path": "iac-template"}, {"path": "other"}],
        "projects": [{"path": path} for path in ACCOUNT_PROJECTS],
        "users": [],
        "members": [],
    }
    for key, value in extra.items():
        world[key] = copy.deepcopy(value)
    return world


def course_user(nn="00", email=None, **overrides):
    user = {"username": f"course-{nn}", "email": email or (P00[2] if nn == "00" else P01[2]),
            "name": "Test Person", "external": True, "projects_limit": 0, "can_create_group": False,
            "admin": False, "bot": False, "state": "active"}
    user.update(overrides)
    return user


def sha256(text):
    return hashlib.sha256(text.encode()).hexdigest()


def write_csv(directory, rows):
    path = Path(directory) / "participants.csv"
    path.write_text("nn,name,email\n" + "".join(",".join(row) + "\n" for row in rows))
    return path


def render(directory, kind, rows=(P00,), *extra):
    """Render one template with render.py into directory; returns the path."""
    out = Path(directory) / f"{kind}.rb"
    if kind == "projects":
        args = ["projects", "--participants", ",".join(row[0] for row in rows)]
    else:
        args = [kind, "--participants-file", str(write_csv(directory, rows))]
    result = subprocess.run([sys.executable, str(GITLAB / "render.py"), *args, "--out", str(out), *extra],
                            capture_output=True, text=True)
    if result.returncode != 0:
        raise AssertionError(f"render.py failed: {result.stderr}")
    return out


class Run:
    def __init__(self, code, stdout, stderr, state):
        self.code = code
        self.out = stdout
        self.err = stderr
        self.lines = stdout.splitlines()
        self.state = state

    def fails(self):
        return [line for line in self.lines if line.startswith("FAIL ")]

    def user(self, username):
        found = [user for user in self.state["users"] if user["username"] == username]
        return found[0] if found else None

    def memberships(self, username):
        return {(m["source_type"], m["source"]): m["level"] for m in self.state["members"] if m["user"] == username}

    def project_levels(self, username):
        return {source: level for (kind, source), level in self.memberships(username).items() if kind == "Project"}

    def group(self, path):
        return [group for group in self.state["groups"] if group["path"] == path][0]

    def project(self, path):
        found = [project for project in self.state["projects"] if project["path"] == path]
        return found[0] if found else None

    def events(self, kind):
        return [event for event in self.state["events"] if event[0] == kind]


class FakeGitLabCase(unittest.TestCase):
    """Runs rendered templates against the fake GitLab."""

    maxDiff = None

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def run_script(self, script, world):
        scenario = self.dir / "scenario.json"
        result = self.dir / "result.json"
        scenario.write_text(json.dumps(world))
        if result.exists():
            result.unlink()
        proc = subprocess.run([RUBY, str(FAKES / "fake_gitlab.rb"), str(scenario), str(script), str(result)],
                              capture_output=True, text=True, timeout=60)
        self.assertTrue(result.exists(), f"fake GitLab did not finish: {proc.stderr}")
        state = json.loads(result.read_text())
        self.assertIsNone(state["crash"], f"script crashed: {state['crash']}\n{proc.stdout}")
        self.assertEqual(proc.returncode, state["exit"])
        return Run(proc.returncode, proc.stdout, proc.stderr, state)


def make_stub_bin(directory, names):
    """Create small shims for stub commands that run tests/fakes/*.py with this Python."""
    bin_dir = Path(directory) / "bin"
    bin_dir.mkdir(exist_ok=True)
    targets = {"az": "az_stub.py", "sleep": "sleep_stub.py", "chown": "vm_stub.py", "gitlab-rails": "vm_stub.py",
               "gitlab-runner": "runner_vm_stub.py", "curl": "runner_vm_stub.py", "sha256sum": "runner_vm_stub.py",
               "uname": "runner_vm_stub.py"}
    # macOS mktemp -d ignores TMPDIR, so this shim puts temp dirs where the test sees them.
    shim = bin_dir / "mktemp"
    shim.write_text('#!/bin/sh\nif [ "$#" = 1 ] && [ "$1" = "-d" ]; then exec /usr/bin/mktemp -d "${TMPDIR:?}/tmp.XXXXXXXX"; fi\n'
                    'exec /usr/bin/mktemp "$@"\n')
    shim.chmod(shim.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    for name in names:
        shim = bin_dir / name
        shim.write_text(f'#!/bin/sh\nexec "{sys.executable}" -B "{FAKES / targets[name]}" {name} "$@"\n')
        shim.chmod(shim.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return bin_dir


def stub_env(directory, bin_dir, **extra):
    home = Path(directory) / "home"
    home.mkdir(exist_ok=True)
    env = {
        "PATH": f"{bin_dir}:{Path(sys.executable).parent}:/usr/bin:/bin",
        "HOME": str(home),
        "TMPDIR": str(home),
        "AZ_STUB_DIR": str(directory),
        "LC_ALL": "C",
        **COURSE_SETTINGS,
    }
    env.update(extra)
    return env


def az_calls(directory):
    log = Path(directory) / "az_calls.jsonl"
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text().splitlines()]
