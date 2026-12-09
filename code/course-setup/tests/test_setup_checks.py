"""Tests for check.sh (run against stubs) and check.ps1 (checked as text)."""

import os
import stat
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

SETUP_DIR = Path(__file__).resolve().parents[3] / "exercises" / "setup"
CHECK_SH = SETUP_DIR / "check.sh"
CHECK_PS1 = SETUP_DIR / "check.ps1"

HOST = "gitlab.example.invalid"
GROUP = "rg-example-participant-00"
SUBSCRIPTION = "00000000-0000-0000-0000-000000000000"
FAKE_TOKEN = "eyJ0eXAiOiJKV1QiLCJhbGciOiJSUzI1NiJ9.FAKE-SECRET-PAYLOAD-0123456789.FAKE-SIGNATURE"

TOFU_STUB = r"""#!/bin/sh
case "$1" in
  version)
    echo "OpenTofu v${STUB_TOFU_VERSION:-1.13.10}"
    echo "on test_platform"
    exit 0
    ;;
  init)
    if [ -n "${STUB_LOG_DIR:-}" ]; then
      pwd > "$STUB_LOG_DIR/init-cwd"
      cp main.tf "$STUB_LOG_DIR/init-main.tf" 2>/dev/null
    fi
    if [ -n "${STUB_INIT_OUT:-}" ]; then
      echo "$STUB_INIT_OUT"
    fi
    if [ -n "${STUB_INIT_SLEEP:-}" ]; then
      sleep "$STUB_INIT_SLEEP"
    fi
    exit "${STUB_INIT_RC:-0}"
    ;;
esac
exit 64
"""

AZ_STUB = r"""#!/bin/sh
echo "accessToken: __TOKEN__"
echo "accessToken: __TOKEN__" >&2
case "$1 $2" in
  "account show") exit "${STUB_AZ_ACCOUNT_RC:-0}" ;;
  "group show") exit "${STUB_AZ_GROUP_RC:-0}" ;;
esac
exit 64
""".replace("__TOKEN__", FAKE_TOKEN)

CURL_STUB = r"""#!/bin/sh
if [ -n "${STUB_CURL_SLEEP:-}" ]; then
  sleep "$STUB_CURL_SLEEP"
fi
exit "${STUB_CURL_RC:-0}"
"""


def write_exe(directory, name, body):
    path = Path(directory) / name
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


class CheckShTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.stubs = Path(self._tmp.name) / "stubs"
        self.logs = Path(self._tmp.name) / "logs"
        self.stubs.mkdir()
        self.logs.mkdir()
        write_exe(self.stubs, "tofu", TOFU_STUB)
        write_exe(self.stubs, "az", AZ_STUB)
        write_exe(self.stubs, "curl", CURL_STUB)

    def run_check(self, extra_env=None, args=None, timeout=60):
        env = dict(os.environ)
        # Minimal system PATH: a real tofu/az/curl must never leak into the test.
        env["PATH"] = str(self.stubs) + os.pathsep + "/usr/bin:/bin:/usr/sbin:/sbin"
        env["STUB_LOG_DIR"] = str(self.logs)
        env["TMPDIR"] = self._tmp.name
        if extra_env:
            env.update(extra_env)
        argv = ["bash", str(CHECK_SH)] + (args if args is not None else [HOST, GROUP, SUBSCRIPTION])
        started = time.monotonic()
        result = subprocess.run(
            argv, env=env, capture_output=True, text=True, timeout=timeout
        )
        result.elapsed = time.monotonic() - started
        return result

    def test_all_ok_prints_five_ok_lines(self):
        result = self.run_check()
        lines = result.stdout.strip().splitlines()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(len(lines), 5, lines)
        for line in lines:
            self.assertTrue(line.startswith("OK "), line)
        steps = [line[3:] for line in lines]
        self.assertEqual(
            steps,
            [
                "tofu version",
                "az account show",
                "az group show",
                "tofu init",
                "GitLab reachable",
            ],
        )

    def test_wrong_tofu_version_fails_with_hint(self):
        result = self.run_check({"STUB_TOFU_VERSION": "1.12.0"})
        lines = result.stdout.strip().splitlines()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(lines), 5, lines)
        self.assertTrue(lines[0].startswith("ERROR tofu version: "), lines[0])
        self.assertIn("1.13.10", lines[0])
        for line in lines[1:]:
            self.assertTrue(line.startswith("OK "), line)

    def test_missing_tofu_fails_with_hint(self):
        (self.stubs / "tofu").unlink()
        result = self.run_check()
        lines = result.stdout.strip().splitlines()
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(lines[0].startswith("ERROR tofu version: "), lines[0])
        self.assertEqual(len(lines), 5, lines)

    def test_az_failures_are_reported_per_step(self):
        result = self.run_check({"STUB_AZ_ACCOUNT_RC": "1", "STUB_AZ_GROUP_RC": "3"})
        lines = result.stdout.strip().splitlines()
        self.assertNotEqual(result.returncode, 0)
        self.assertTrue(lines[1].startswith("ERROR az account show: "), lines[1])
        self.assertTrue(lines[2].startswith("ERROR az group show: "), lines[2])

    def test_unreachable_gitlab_fails_after_timeout_not_hang(self):
        result = self.run_check(
            {"STUB_CURL_SLEEP": "30", "CHECK_GITLAB_TIMEOUT": "2"}, timeout=25
        )
        lines = result.stdout.strip().splitlines()
        self.assertLess(result.elapsed, 15, "script did not honour the timeout")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(lines), 5, lines)
        self.assertTrue(lines[4].startswith("ERROR GitLab reachable: "), lines[4])

    def test_tofu_init_timeout_is_honoured(self):
        result = self.run_check(
            {"STUB_INIT_SLEEP": "30", "CHECK_INIT_TIMEOUT": "2"}, timeout=25
        )
        lines = result.stdout.strip().splitlines()
        self.assertLess(result.elapsed, 15, "script did not honour the timeout")
        self.assertTrue(lines[3].startswith("ERROR tofu init: "), lines[3])

    def test_tofu_init_uses_temp_dir_with_azurerm_and_removes_it(self):
        result = self.run_check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        init_cwd = (self.logs / "init-cwd").read_text().strip()
        main_tf = (self.logs / "init-main.tf").read_text()
        self.assertIn("hashicorp/azurerm", main_tf)
        self.assertIn('"~> 4.81"', main_tf)
        self.assertFalse(Path(init_cwd).exists(), "temp dir was not removed")
        self.assertNotEqual(Path(init_cwd).resolve(), Path.cwd().resolve())

    def test_tofu_init_failure_still_removes_temp_dir(self):
        result = self.run_check({"STUB_INIT_RC": "1"})
        lines = result.stdout.strip().splitlines()
        self.assertTrue(lines[3].startswith("ERROR tofu init: "), lines[3])
        init_cwd = (self.logs / "init-cwd").read_text().strip()
        self.assertFalse(Path(init_cwd).exists())

    def test_init_x509_error_names_certificate_case(self):
        result = self.run_check(
            {
                "STUB_INIT_RC": "1",
                "STUB_INIT_OUT": "Error: tls: failed to verify certificate: x509: certificate signed by unknown authority",
            }
        )
        lines = result.stdout.strip().splitlines()
        self.assertTrue(lines[3].startswith("ERROR tofu init: "), lines[3])
        self.assertIn("Certificate problem", lines[3])
        self.assertIn("README", lines[3])
        self.assertNotIn("x509: certificate signed", lines[3])

    def test_init_failure_without_certificate_has_no_certificate_hint(self):
        result = self.run_check({"STUB_INIT_RC": "1", "STUB_INIT_OUT": "Error: timeout"})
        lines = result.stdout.strip().splitlines()
        self.assertNotIn("Certificate problem", lines[3])

    def test_curl_certificate_rc_gives_certificate_hint(self):
        for rc in ("60", "35", "51", "58"):
            result = self.run_check({"STUB_CURL_RC": rc})
            lines = result.stdout.strip().splitlines()
            self.assertTrue(lines[4].startswith("ERROR GitLab reachable: "), lines[4])
            self.assertIn("Certificate problem", lines[4], rc)

    def test_curl_other_rc_has_no_certificate_hint(self):
        result = self.run_check({"STUB_CURL_RC": "6"})
        lines = result.stdout.strip().splitlines()
        self.assertNotIn("Certificate problem", lines[4])

    def test_no_secret_printed(self):
        for extra in (
            {},
            {"STUB_AZ_ACCOUNT_RC": "1", "STUB_AZ_GROUP_RC": "1"},
        ):
            result = self.run_check(extra)
            combined = result.stdout + result.stderr
            self.assertNotIn(FAKE_TOKEN, combined)
            self.assertNotIn("FAKE-SECRET", combined)
            self.assertNotIn("accessToken", combined)

    def test_missing_arguments_fail_cleanly(self):
        result = self.run_check(args=[])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ERROR", result.stdout)

    def test_rejects_unsafe_host_argument(self):
        result = self.run_check(args=["gitlab.example.invalid/x;id", GROUP, SUBSCRIPTION])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ERROR", result.stdout)

    def test_output_is_ascii_only(self):
        result = self.run_check({"STUB_TOFU_VERSION": "1.12.0"})
        result.stdout.encode("ascii")


class CheckPs1StaticTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = CHECK_PS1.read_bytes()
        cls.text = cls.raw.decode("utf-8")

    def test_ps1_has_same_steps_and_timeouts(self):
        text = self.text
        for step in (
            "tofu version",
            "az account show",
            "az group show",
            "tofu init",
            "GitLab reachable",
        ):
            self.assertIn(step, text)
        self.assertIn("1.13.10", text)
        self.assertIn("~> 4.81", text)
        self.assertRegex(text, r"\$InitTimeoutSec\s*=\s*120\b")
        self.assertRegex(text, r"\$GitLabTimeoutSec\s*=\s*15\b")
        self.assertIn("OK ", text)
        self.assertIn("ERROR ", text)
        self.assertRegex(text, r"\$GitLabHost")
        self.assertRegex(text, r"\$ResourceGroup")
        self.assertRegex(text, r"(?i)exit\s+1")

    def test_ps1_avoids_ps7_only_syntax(self):
        text = self.text
        self.assertNotIn("??", text)
        self.assertNotIn("?.", text)
        self.assertNotIn("?[", text)
        self.assertNotIn("&&", text)
        self.assertNotIn("||", text)
        self.assertNotRegex(text, r"[\w\)\]\$}]\s\?\s")  # ternary: cond ? a : b
        self.assertNotIn("-Parallel", text)

    def test_ps1_is_ascii_only(self):
        # Windows PowerShell 5.1 reads BOM-less files as ANSI; umlauts would break.
        self.raw.decode("ascii")

    def test_ps1_caches_process_handle_after_start(self):
        # Windows PowerShell 5.1: ExitCode can be $null unless the handle is cached.
        self.assertRegex(
            self.text,
            r"Start-Process\s+@startArgs\s*\r?\n(\s*#[^\n]*\n)*\s*\$null\s*=\s*\$proc\.Handle",
        )

    def test_ps1_has_certificate_hints(self):
        self.assertIn("Certificate problem", self.text)
        self.assertRegex(self.text, r"x509\|certificate")

    def test_ps1_does_not_print_az_output(self):
        # az output must be redirected, never echoed
        self.assertRegex(self.text, r"RedirectStandardOutput")

    def test_ps1_removes_temp_dir_in_finally(self):
        self.assertRegex(self.text, r"(?is)finally\s*\{[^}]*Remove-Item")


class CheckShStaticTest(unittest.TestCase):
    def test_sh_defaults_match_brief(self):
        text = CHECK_SH.read_text()
        self.assertRegex(text, r"CHECK_INIT_TIMEOUT:-120\}")
        self.assertRegex(text, r"CHECK_GITLAB_TIMEOUT:-15\}")
        self.assertIn("1.13.10", text)
        self.assertTrue(text.startswith("#!/usr/bin/env bash"))
        self.assertNotRegex(text, r"(?m)^\s*set\s+-[a-z]*e")

    def test_sh_is_executable(self):
        self.assertTrue(os.access(CHECK_SH, os.X_OK))


if __name__ == "__main__":
    unittest.main()
