"""Behaviour of run_lib.sh and the run wrappers against stub az, chown and gitlab-rails."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from harness import GITLAB, P00, az_calls, make_stub_bin, stub_env, write_csv

CLOSING = "The run command is deleted. Note the one-time passwords now"
WRAPPERS = ("run_accounts.sh", "run_remove_accounts.sh", "run_projects.sh")


class WrapperCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.bin = make_stub_bin(self.dir, ("az", "sleep"))
        self.csv = write_csv(self.dir, [P00])

    def run_wrapper(self, name="run_accounts.sh", config=None, args=None):
        (self.dir / "az_config.json").write_text(json.dumps(config or {}))
        for leftover in ("rc_state.json", "az_calls.jsonl", "wrapper.sh"):
            (self.dir / leftover).unlink(missing_ok=True)
        if args is None:
            args = ["00"] if name == "run_projects.sh" else [str(self.csv), "00"]
        env = stub_env(self.dir, self.bin, GITLAB_VM_RG="rg-fake", GITLAB_VM_NAME="vm-fake", AZ_SUBSCRIPTION="sub-fake")
        result = subprocess.run(["bash", str(GITLAB / name), *args], env=env, capture_output=True, text=True,
                                timeout=120)
        result.calls = [c for c in az_calls(self.dir) if c["cmd"] == "run-command"]
        result.verbs = [c["verb"] + ("+view" if "--expand" in c["args"] else "") for c in result.calls]
        rc_state = self.dir / "rc_state.json"
        result.rc_exists = (any(s["exists"] for s in json.loads(rc_state.read_text()).values())
                            if rc_state.exists() else False)
        result.home_left = sorted(p.name for p in (self.dir / "home").iterdir() if p.name not in (".azure", ".azure-sandbox"))
        return result

    def assert_failed_after_run(self, result):
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn(CLOSING, result.stdout + result.stderr)
        self.assertFalse(result.rc_exists, "the run command must still be deleted")


class RunResultTests(WrapperCase):
    """N1, N3: the wrappers exit 0 only if the script on the VM succeeded."""

    def test_success_shows_output_deletes_and_closes(self):
        view = {"executionState": "Succeeded", "exitCode": 0, "output": "CREATED course-00 one-time password: x",
                "error": ""}
        result = self.run_wrapper(config={"instance_view": view})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("CREATED course-00 one-time password: x", result.stdout)
        self.assertIn(CLOSING, result.stdout)
        self.assertEqual(result.verbs, ["show", "create", "show+view", "delete", "show"])
        self.assertFalse(result.rc_exists)
        self.assertEqual(result.home_left, [], "local temporary files are removed")
        script = [a for c in result.calls if c["verb"] == "create" for a in c["args"] if a.startswith("@")][0][1:]
        self.assertTrue(script.startswith(str(self.dir / "home")), script)
        self.assertFalse(Path(script).parent.exists())

    def test_other_wrappers_succeed_on_success(self):
        for name in WRAPPERS[1:]:
            with self.subTest(name):
                result = self.run_wrapper(name)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.verbs, ["show", "create", "show+view", "delete", "show"])

    def test_failed_script_fails_every_wrapper(self):
        view = {"executionState": "Failed", "exitCode": 1, "output": "FAIL course-00 something\nfailures=1",
                "error": "trace"}
        for name in WRAPPERS:
            with self.subTest(name):
                result = self.run_wrapper(name, {"instance_view": view})
                self.assert_failed_after_run(result)
                self.assertIn("FAIL course-00 something", result.stdout, "output is still shown")

    def test_only_succeeded_with_exit_code_zero_counts(self):
        bad_views = {
            "succeeded, exit 1": {"executionState": "Succeeded", "exitCode": 1},
            "failed, exit 0": {"executionState": "Failed", "exitCode": 0},
            "running": {"executionState": "Running", "exitCode": 0},
            "pending": {"executionState": "Pending", "exitCode": 0},
            "unknown": {"executionState": "Unknown", "exitCode": 0},
            "timed out": {"executionState": "TimedOut", "exitCode": 0},
            "canceled": {"executionState": "Canceled", "exitCode": 0},
            "new state": {"executionState": "Suspended", "exitCode": 0},
            "no state": {"exitCode": 0},
            "no exit code": {"executionState": "Succeeded"},
            "exit code as text": {"executionState": "Succeeded", "exitCode": "0"},
            "exit code null": {"executionState": "Succeeded", "exitCode": None},
            "exit code false": {"executionState": "Succeeded", "exitCode": False},
            "not an object": [],
        }
        for label, view in bad_views.items():
            with self.subTest(label):
                result = self.run_wrapper(config={"instance_view": view})
                self.assert_failed_after_run(result)

    def test_failing_show_is_a_failure_even_with_a_good_looking_result(self):
        result = self.run_wrapper(config={"view_exit": 1})
        self.assert_failed_after_run(result)

    def test_unreadable_result_fails(self):
        result = self.run_wrapper(config={"instance_view": None})
        self.assert_failed_after_run(result)

    def test_failed_create_fails(self):
        result = self.run_wrapper(config={"create_exit": 1})
        self.assert_failed_after_run(result)


class RunCommandLifecycleTests(WrapperCase):
    """I3, N4: leftover check before the run, confirmed deletion after it."""

    def test_leftover_run_command_aborts_before_create(self):
        for name in WRAPPERS:
            with self.subTest(name):
                result = self.run_wrapper(name, {"leftover": True})
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("already exists", result.stderr)
                self.assertEqual(result.verbs, ["show"], "no create, and the leftover is not deleted")
                self.assertNotIn(CLOSING, result.stdout + result.stderr)

    def test_unknown_show_error_aborts_before_create(self):
        result = self.run_wrapper(config={"show_error": ["before_create"]})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("could not check", result.stderr)
        self.assertEqual(result.verbs, ["show"])

    def test_missing_parent_is_not_taken_as_absent(self):
        result = self.run_wrapper(config={"not_found_code": "ParentResourceNotFound"})
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.verbs, ["show"])

    def test_delete_is_retried(self):
        result = self.run_wrapper(config={"delete_failures": 1})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.verbs.count("delete"), 2)
        self.assertIn(CLOSING, result.stdout)

    def test_undeletable_run_command_fails_loudly(self):
        result = self.run_wrapper(config={"delete_failures": 99})
        self.assertEqual(result.returncode, 1)
        self.assertIn("ERROR: run command course-accounts could not be deleted", result.stderr)
        self.assertEqual(result.verbs.count("delete"), 3)
        self.assertNotIn(CLOSING, result.stdout + result.stderr)

    def test_unconfirmed_deletion_fails_loudly(self):
        result = self.run_wrapper(config={"show_error": ["after_delete"]})
        self.assertEqual(result.returncode, 1)
        self.assertIn("could not be deleted", result.stderr)
        self.assertEqual(result.verbs.count("delete"), 3)
        self.assertNotIn(CLOSING, result.stdout + result.stderr)

    def test_expires_is_passed_to_the_accounts_script(self):
        result = self.run_wrapper(args=[str(self.csv), "00", "--expires", "2099-01-02"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("EXPIRES = '2099-01-02'", (self.dir / "wrapper.sh").read_text())

    def test_usage_errors_touch_nothing(self):
        for name, args in (("run_accounts.sh", []), ("run_projects.sh", ["0"]), ("run_remove_accounts.sh", ["x", "y"]),
                           ("run_accounts.sh", [str(self.csv), "00", "--expires"]),
                           ("run_accounts.sh", [str(self.csv), "00", "--expires", "--reset"])):
            with self.subTest(name):
                result = self.run_wrapper(name, args=args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.calls, [])


class VmWrapperTests(WrapperCase):
    """I1: on the VM the script runs as git from a private directory that is removed."""

    def run_on_vm(self, **env_extra):
        result = self.run_wrapper()
        self.assertEqual(result.returncode, 0, result.stderr)
        wrapper = self.dir / "wrapper.sh"
        vm = self.dir / "vm"
        vm.mkdir()
        (vm / "tmp").mkdir()
        bin_dir = make_stub_bin(vm, ("chown", "gitlab-rails"))
        env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "TMPDIR": str(vm / "tmp"), "VM_STUB_DIR": str(vm), **env_extra}
        # root's usual umask on the VM
        proc = subprocess.run(["/bin/sh", "-c", 'umask 022; exec /bin/sh "$0"', str(wrapper)], env=env,
                              capture_output=True, text=True, timeout=60)
        return wrapper.read_text(), vm, proc

    def test_script_runs_as_git_from_private_directory(self):
        wrapper, vm, proc = self.run_on_vm(VM_STUB_EXIT="7")
        self.assertEqual(proc.returncode, 7, "the exit code of gitlab-rails is passed on")
        call = json.loads((vm / "gitlab_rails.jsonl").read_text())
        script_dir = call["dir"]
        self.assertEqual(call["args"], ["runner", f"{script_dir}/script.rb"])
        self.assertEqual(call["dir_mode"], "0o700")
        self.assertEqual(call["file_mode"], "0o600")
        chowns = [json.loads(line) for line in (vm / "chown.jsonl").read_text().splitlines()]
        self.assertIn(["git:git", script_dir], chowns)
        self.assertIn(["git:git", f"{script_dir}/script.rb"], chowns)
        embedded = wrapper.split("<<'RUBY_EOF'\n", 1)[1].split("\nRUBY_EOF\n", 1)[0] + "\n"
        self.assertEqual((vm / "captured.rb").read_text(), embedded)
        self.assertIn("PARTICIPANTS = [['00', 'Test Person', 'test.person@example.invalid']]", embedded)
        self.assertTrue(script_dir.startswith(str(vm / "tmp")), script_dir)
        self.assertFalse(Path(script_dir).exists(), "the script directory is removed")
        self.assertEqual(list((vm / "tmp").iterdir()), [])

    def test_failing_chown_stops_before_the_script_runs(self):
        _, vm, proc = self.run_on_vm(VM_STUB_CHOWN_FAIL="1")
        self.assertNotEqual(proc.returncode, 0)
        self.assertFalse((vm / "gitlab_rails.jsonl").exists())
        self.assertEqual(list((vm / "tmp").iterdir()), [])


if __name__ == "__main__":
    unittest.main()
