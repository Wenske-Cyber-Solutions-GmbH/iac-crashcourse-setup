"""register-runner.sh on a VM: waits for the first boot, then registers one runner."""
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "register-runner.sh"


class RegisterScript(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.bin = self.dir / "bin"
        self.bin.mkdir()
        self.runner_dir = self.dir / "etc"
        self.runner_dir.mkdir()

    def stub(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/sh\n" + body)
        path.chmod(0o755)

    def run_script(self):
        env = {"PATH": f"{self.bin}:/usr/bin:/bin", "RUNNER_DIR": str(self.runner_dir), "RUNNER_NAME": "ci",
               "RUNNER_TOKEN": "test-token", "GITLAB_URL": "https://gitlab.test", "AZURE_MODE": "none"}
        return subprocess.run(["sh", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=30)

    def test_stops_when_gitlab_runner_is_missing(self):
        result = self.run_script()
        self.assertEqual(result.returncode, 1)
        self.assertIn("gitlab-runner is not installed", result.stderr)

    def test_waits_for_cloud_init_before_registering(self):
        log = self.dir / "calls"
        self.stub("cloud-init", f'echo "cloud-init $*" >> "{log}"\n')
        self.stub("gitlab-runner", f'echo "gitlab-runner $1" >> "{log}"\n'
                                   f'printf \'  name = "ci"\\n  id = 1\\n\' > "{self.runner_dir}/config.toml"\n')
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(log.read_text().splitlines(), ["cloud-init status --wait", "gitlab-runner register"])
        self.assertNotIn("test-token", result.stdout + result.stderr)

    def test_a_cloud_init_error_still_checks_gitlab_runner(self):
        self.stub("cloud-init", "exit 1\n")
        result = self.run_script()
        self.assertEqual(result.returncode, 1)
        self.assertIn("cloud-init reported an error", result.stderr)
        self.assertIn("gitlab-runner is not installed", result.stderr)


if __name__ == "__main__":
    unittest.main()
