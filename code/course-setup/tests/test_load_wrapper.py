"""Behaviour of checks/run_load_test.sh against the stub az (nothing reaches Azure)."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from harness import REPO, az_calls, make_stub_bin, stub_env

WRAPPER = REPO / "checks" / "run_load_test.sh"


class LoadWrapperTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.bin = make_stub_bin(self.dir, ("az", "sleep"))

    def run_wrapper(self, args, config=None, **env):
        (self.dir / "az_config.json").write_text(json.dumps(config or {}))
        for leftover in ("rc_state.json", "az_calls.jsonl"):
            (self.dir / leftover).unlink(missing_ok=True)
        environment = stub_env(self.dir, self.bin, GITLAB_VM_RG="rg-fake", GITLAB_VM_NAME="vm-fake",
                               AZ_SUBSCRIPTION="sub-fake")
        environment.update(env)
        result = subprocess.run(["bash", str(WRAPPER), *args], env=environment, capture_output=True, text=True,
                                timeout=120)
        result.calls = [c for c in az_calls(self.dir) if c["cmd"] == "run-command"]
        result.names = [c["args"][c["args"].index("--name") + 1] for c in result.calls if c["verb"] == "create"]
        return result

    def test_each_mode_runs_its_rendered_script_once(self):
        for mode in ("open", "report", "cleanup"):
            with self.subTest(mode):
                result = self.run_wrapper([mode, "--participants", "01,02"])
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.names, [f"course-load-{mode}"])
                ruby = (self.dir / f"course-load-{mode}.sh").read_text()
                self.assertIn(f"MODE = '{mode}'", ruby)
                self.assertIn("PARTICIPANTS = ['01', '02']", ruby)
                self.assertIn("gitlab-rails runner", ruby)
                self.assertEqual(sorted(p.name for p in (self.dir / "home").iterdir() if p.name not in (".azure", ".azure-sandbox")),
                                 [])

    def test_count_is_passed_on(self):
        result = self.run_wrapper(["report", "--count", "3"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PARTICIPANTS = ['01', '02', '03']", (self.dir / "course-load-report.sh").read_text())

    def test_report_output_is_shown_for_load_report(self):
        view = {"executionState": "Succeeded", "exitCode": 0, "error": "",
                "output": 'pipelines=1 of 1\n[{"nn": "01", "id": 7, "status": "success"}]'}
        result = self.run_wrapper(["report", "--participants", "01"], {"instance_view": view})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('[{"nn": "01", "id": 7, "status": "success"}]', result.stdout)

    def test_bad_arguments_run_nothing(self):
        for args in ([], ["merge"], ["open", "--participants", "1"], ["open", "--count", "0"],
                     ["open", "--count", "2", "--participants", "01"], ["open", "--participants"]):
            with self.subTest(args):
                result = self.run_wrapper(args)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.calls, [])

    def test_missing_gitlab_vm_runs_nothing(self):
        result = self.run_wrapper(["open"], GITLAB_VM_NAME="")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.calls, [])

    def test_failed_script_fails_and_still_deletes(self):
        view = {"executionState": "Failed", "exitCode": 1, "output": "FAIL open load/01\nfailures=1", "error": ""}
        result = self.run_wrapper(["open"], {"instance_view": view})
        self.assertEqual(result.returncode, 1)
        self.assertIn("delete", [c["verb"] for c in result.calls])
        self.assertIn("FAIL open load/01", result.stdout)


if __name__ == "__main__":
    unittest.main()
