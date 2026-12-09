"""render.py output and what must never appear in the rendered scripts."""
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from harness import COURSE_SETTINGS  # noqa: F401 (sets the course settings for subprocesses)

REPO = Path(__file__).resolve().parents[1]
GITLAB = REPO / "setup" / "gitlab"


class RenderCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def run_render(self, *args):
        return subprocess.run(
            [sys.executable, str(GITLAB / "render.py"), *args],
            capture_output=True,
            text=True,
        )

    def projects(self, numbers="00,01,02", *extra):
        out = self.dir / "projects.rb"
        result = self.run_render("projects", "--participants", numbers, "--out", str(out), *extra)
        self.assertEqual(result.returncode, 0, result.stderr)
        return out.read_text()

    def csv(self, text):
        path = self.dir / "participants.csv"
        path.write_text(text)
        return path

    def accounts(self, text="00,Test Person,test.person@example.invalid\n01,Erika Muster,erika@example.invalid\n", *extra):
        out = self.dir / "accounts.rb"
        result = self.run_render(
            "accounts", "--participants-file", str(self.csv(text)), "--out", str(out), *extra
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return out.read_text()

    def remove(self, text="00,A B,a@example.invalid\n", *extra):
        out = self.dir / "remove.rb"
        result = self.run_render("remove-accounts", "--participants-file", str(self.csv(text)), "--out", str(out), *extra)
        self.assertEqual(result.returncode, 0, result.stderr)
        return out.read_text()


class ProjectsScriptTests(RenderCase):
    def test_projects_script_has_no_secret_or_password(self):
        text = self.projects()
        for word in ("password", "token", "secret", "securerandom", "@", "ENV[", "ARGV"):
            self.assertNotIn(word.lower(), text.lower(), word)

    def test_each_participant_gets_own_state_project(self):
        text = self.projects("00,07,42")
        self.assertIn("PARTICIPANTS = ['00', '07', '42']", text)
        self.assertIn('"state-#{nn}"', text)
        self.assertNotIn("__PARTICIPANTS__", text)

    def test_protect_main_is_opt_in(self):
        self.assertIn("PROTECT_MAIN = false", self.projects())
        self.assertIn("PROTECT_MAIN = true", self.projects("00", "--protect-main"))

    def test_no_membership_changes_in_projects_script(self):
        text = self.projects()
        self.assertNotIn("add_member", text)
        self.assertNotIn("User.create", text)

    @unittest.skipUnless(shutil.which("ruby"), "ruby not installed")
    def test_rendered_scripts_are_valid_ruby(self):
        for text in (self.projects(), self.projects("00", "--protect-main"), self.accounts(), self.remove()):
            path = self.dir / "check.rb"
            path.write_text(text)
            result = subprocess.run(["ruby", "-c", str(path)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)


class AccountsScriptTests(RenderCase):
    def test_expires_is_optional_and_rendered_as_a_literal(self):
        self.assertIn("EXPIRES = nil", self.accounts())
        self.assertIn("EXPIRES = '2099-01-02'", self.accounts(
            "00,Test Person,test.person@example.invalid\n", "--expires", "2099-01-02"))

    def test_expires_must_be_a_future_calendar_date(self):
        import datetime
        today = datetime.date.today()
        bad = ["2099-13-01", "2099-1-02", "2099-01-02x", "02.01.2099", "", today.isoformat(),
               (today - datetime.timedelta(days=1)).isoformat()]
        for value in bad:
            with self.subTest(value):
                result = self.run_render("accounts", "--participants-file",
                                         str(self.csv("00,A B,a@example.invalid\n")),
                                         "--out", str(self.dir / "x.rb"), "--expires", value)
                self.assertEqual(result.returncode, 1, value)
                self.assertFalse((self.dir / "x.rb").exists())
        tomorrow = (today + datetime.timedelta(days=1)).isoformat()
        self.assertIn(f"EXPIRES = '{tomorrow}'", self.accounts("00,A B,a@example.invalid\n", "--expires", tomorrow))

    def test_accounts_template_reads_password_from_server_side_random_only(self):
        text = self.accounts()
        self.assertIn("SecureRandom", text)
        for forbidden in ("ENV[", "ARGV", "STDIN", "$stdin"):
            self.assertNotIn(forbidden, text)
        self.assertNotRegex(text, r"\bgets\b")
        # Every password assignment comes from the generator method.
        assignments = re.findall(r"^\s*password\s*=\s*(.+)$", text, flags=re.M)
        self.assertTrue(assignments)
        for value in assignments:
            self.assertEqual(value.strip(), "new_password")
        # Rendering never carries a password-looking value from the CSV.
        withpw = self.accounts("00,Test Person,test@example.invalid\n")
        self.assertNotIn("password:", withpw.split("PARTICIPANTS", 1)[1].split("\n\n", 1)[0])

    def test_names_and_emails_come_from_csv_and_are_quoted(self):
        text = self.accounts("00,Anna O'Neil #{x},anna@example.invalid\n")
        self.assertIn("['00', 'Anna O\\'Neil #{x}', 'anna@example.invalid']", text)

    def test_header_row_is_skipped(self):
        text = self.accounts("nn,name,email\n00,A B,a@example.invalid\n")
        self.assertNotIn("'nn'", text)
        self.assertIn("'00'", text)

    def test_only_filter(self):
        text = self.accounts(
            "00,A B,a@example.invalid\n01,C D,c@example.invalid\n", "--only", "00"
        )
        self.assertIn("'a@example.invalid'", text)
        self.assertNotIn("'c@example.invalid'", text)

    def test_output_file_is_private(self):
        self.accounts()
        mode = (self.dir / "accounts.rb").stat().st_mode & 0o777
        self.assertEqual(mode, 0o600)

    def test_batch_of_more_than_five_is_rejected(self):
        rows = "".join(f"{i:02d},N{i},n{i}@example.invalid\n" for i in range(6))
        out = self.dir / "x.rb"
        result = self.run_render("accounts", "--participants-file", str(self.csv(rows)), "--out", str(out))
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(out.exists())
        self.accounts(rows, "--only", "00,01,02,03,04")
        self.assertEqual(self.run_render("accounts", "--participants-file", str(self.csv(rows)),
                                         "--out", str(self.dir / "y.rb"), "--only", "00,01,02,03,04,05").returncode, 1)

    def test_reset_needs_only(self):
        out = self.dir / "x.rb"
        result = self.run_render("accounts", "--participants-file", str(self.csv("00,A B,a@example.invalid\n")),
                                 "--out", str(out), "--reset")
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(out.exists())
        self.assertIn("RESET = true", self.accounts("00,A B,a@example.invalid\n", "--only", "00", "--reset"))
        self.assertIn("RESET = false", self.accounts())


class RemoveAccountsScriptTests(RenderCase):
    def test_no_secrets_and_only_filter(self):
        text = self.remove("00,A B,a@example.invalid\n01,C D,c@example.invalid\n", "--only", "01")
        self.assertNotIn("SecureRandom", text)
        self.assertNotIn("password", text.lower())
        self.assertNotIn("a@example.invalid", text)
        self.assertIn("'c@example.invalid'", text)

    def test_removal_has_no_batch_limit(self):
        rows = "".join(f"{i:02d},N{i},n{i}@example.invalid\n" for i in range(8))
        self.assertIn("'07'", self.remove(rows))


class RenderValidationTests(RenderCase):
    def fails(self, *args):
        result = self.run_render(*args)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.dir / "x.rb").exists())
        return result

    def test_rejects_bad_numbers(self):
        for bad in ("0", "000", "ab", "00,00", "00,,01", "", "00;01", "-1"):
            self.fails("projects", "--participants", bad, "--out", str(self.dir / "x.rb"))

    def test_rejects_bad_csv(self):
        for text in (
            "00,Name\n",
            "00,Name,not-an-email\n",
            "00,Name,a@example.invalid\n00,Other,b@example.invalid\n",
            "0,Name,a@example.invalid\n",
            "00,,a@example.invalid\n",
            "",
        ):
            self.fails(
                "accounts", "--participants-file", str(self.csv(text)), "--out", str(self.dir / "x.rb")
            )

    def test_refuses_output_inside_repository(self):
        target = REPO / "setup" / "gitlab" / "should_not_exist.rb"
        result = self.run_render("projects", "--participants", "00", "--out", str(target))
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(target.exists())

    def test_csv_values_never_land_in_repository_files(self):
        needle = "zed." + "zebra"
        self.accounts(f"99,Zed Zebra,{needle}@example.invalid\n")
        for path in REPO.rglob("*"):
            if path.is_file() and ".terraform" not in path.parts and ".git" not in path.parts:
                if path.suffix in {".py", ".sh", ".tmpl", ".md", ".tf"}:
                    self.assertNotIn(needle, path.read_text(errors="ignore"), str(path))


def script_text(*names):
    return "\n".join((GITLAB / n).read_text() for n in names)


class RunScriptTests(unittest.TestCase):
    ENTRIES = ("run_accounts.sh", "run_remove_accounts.sh", "run_projects.sh")

    def test_strict_mode_and_sandbox_profile(self):
        for name in self.ENTRIES:
            text = (GITLAB / name).read_text()
            self.assertIn("set -euo pipefail", text, name)
            self.assertIn('AZURE_CONFIG_DIR="${AZURE_CONFIG_DIR:-$HOME/.azure}"', text, name)
            self.assertIn("run_lib.sh", text, name)

    def test_no_password_is_passed_or_stored(self):
        text = script_text("run_lib.sh", *self.ENTRIES)
        self.assertNotIn("--protected-parameters", text)
        self.assertNotRegex(text, r"(?i)password\s*=")
        self.assertNotIn("/root/", text)

    def test_no_environment_specific_values(self):
        text = script_text("run_lib.sh", "run_result.py", *self.ENTRIES)
        for var in ("GITLAB_VM_RG", "GITLAB_VM_NAME", "AZ_SUBSCRIPTION"):
            self.assertIn(var, text)
        self.assertNotRegex(text, r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")

    def test_scripts_are_valid_bash(self):
        for name in ("run_lib.sh",) + self.ENTRIES:
            result = subprocess.run(["bash", "-n", str(GITLAB / name)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, f"{name}: {result.stderr}")


if __name__ == "__main__":
    unittest.main()
