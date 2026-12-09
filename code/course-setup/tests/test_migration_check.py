import io
import json
import os
import re
import shutil
import signal
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "checks"))

import migration_check  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "migration"
TOFU = "/opt/fake/tofu"


def fixture(name):
    return (FIXTURES / name).read_text(encoding="utf-8")


class FakeTofu:
    """Records calls and plays a scripted tofu."""

    def __init__(self, show_output, fail_on=(), code_on=None, raise_on=None):
        self.show_output = show_output
        self.fail_on = set(fail_on)
        self.code_on = dict(code_on or {})  # subcommand -> exit code
        self.raise_on = dict(raise_on or {})  # subcommand -> exception
        self.calls = []  # (subcommand, argv, cwd, files seen in cwd)
        self.state_seen_by_plan = None
        self.backend_seen = {}

    def __call__(self, argv, cwd):
        cwd = Path(cwd)
        sub = argv[1]
        self.calls.append((sub, list(argv), cwd))
        self.backend_seen[sub] = "".join(
            p.read_text() for p in sorted(cwd.glob("*.tf"))
        )
        if sub in self.raise_on:
            raise self.raise_on[sub]
        if sub in self.code_on:
            return self.code_on[sub], "", "code in %s" % sub
        if sub in self.fail_on:
            return 1, "", "boom in %s" % sub
        if sub == "apply":
            (cwd / "terraform.tfstate").write_text('{"serial": 1}')
        if sub == "plan":
            self.state_seen_by_plan = (cwd / "terraform.tfstate").is_file()
        if sub == "show":
            return 0, self.show_output, ""
        return 0, "", ""

    def subcommands(self):
        return [c[0] for c in self.calls]


class MigrationCheckBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.src_from = self.make_lab("lab2")
        self.src_to = self.make_lab("lab3")
        self.stdout = io.StringIO()
        self.stderr = io.StringIO()

    def make_lab(self, name):
        lab = self.root / name / "solution"
        lab.mkdir(parents=True)
        (lab / "versions.tf").write_text(
            'terraform {\n  backend "http" {}\n\n  required_version = ">= 1.9.0"\n}\n'
        )
        (lab / "main.tf").write_text('# %s\n' % name)
        (lab / "terraform.tfstate").write_text("SHOULD-NOT-BE-COPIED")
        (lab / ".terraform").mkdir()
        (lab / ".terraform" / "junk").write_text("x")
        return lab

    def run_check(self, runner, extra=None):
        argv = [
            "--from", str(self.src_from),
            "--to", str(self.src_to),
            "--tofu", TOFU,
        ] + (extra or [])
        return migration_check.main(
            argv, runner=runner, stdout=self.stdout, stderr=self.stderr
        )


class TestPlanParsing(unittest.TestCase):
    def test_move_only_plan_passes(self):
        plan = json.loads(fixture("plan_move_only.json"))
        self.assertEqual(migration_check.find_destroying_changes(plan), [])

    def test_delete_action_fails(self):
        plan = json.loads(fixture("plan_delete.json"))
        self.assertEqual(
            migration_check.find_destroying_changes(plan),
            ["azurerm_virtual_network.spoke"],
        )

    def test_replace_counts_as_delete(self):
        plan = json.loads(fixture("plan_replace.json"))
        self.assertEqual(
            migration_check.find_destroying_changes(plan),
            ['azurerm_subnet.this["app"]', "azurerm_route_table.lab"],
        )

    def test_plan_without_resource_changes_passes(self):
        self.assertEqual(
            migration_check.find_destroying_changes({"format_version": "1.2"}),
            [],
        )

    def test_plan_without_format_version_is_rejected(self):
        with self.assertRaises(ValueError):
            migration_check.find_destroying_changes({})
        with self.assertRaises(ValueError):
            migration_check.summarize({})

    def test_malformed_resource_change_is_rejected(self):
        with self.assertRaises(ValueError):
            migration_check.find_destroying_changes(
                {"resource_changes": [{"address": "x"}]}
            )

    def test_summarize_counts_moves_and_actions(self):
        plan = json.loads(fixture("plan_move_only.json"))
        summary = migration_check.summarize(plan)
        self.assertEqual(summary["moved"], 1)
        self.assertEqual(summary["create"], 1)
        self.assertEqual(summary["update"], 1)
        self.assertEqual(summary["delete"], 0)


class TestStripBackend(unittest.TestCase):
    def test_removes_empty_backend_block(self):
        text = 'terraform {\n  backend "http" {}\n  x = 1\n}\n'
        out = migration_check.strip_backend(text)
        self.assertNotIn("backend", out)
        self.assertIn("x = 1", out)

    def test_removes_backend_block_with_body(self):
        text = 'terraform {\n  backend "http" {\n    address = "x"\n  }\n}\n'
        self.assertNotIn("backend", migration_check.strip_backend(text))

    def test_leaves_other_text_alone(self):
        text = 'resource "a" "b" {}\n'
        self.assertEqual(migration_check.strip_backend(text), text)


class TestRun(MigrationCheckBase):
    def test_pass_applies_plans_and_destroys(self):
        runner = FakeTofu(fixture("plan_move_only.json"))
        code = self.run_check(runner)
        self.assertEqual(code, 0, self.stderr.getvalue())
        self.assertEqual(
            runner.subcommands(),
            ["init", "apply", "init", "plan", "show", "destroy"],
        )
        self.assertTrue(runner.state_seen_by_plan)
        self.assertIn("PASS", self.stdout.getvalue())

    def test_delete_in_plan_exits_1_and_still_destroys(self):
        runner = FakeTofu(fixture("plan_delete.json"))
        code = self.run_check(runner)
        self.assertEqual(code, 1)
        self.assertEqual(runner.subcommands()[-1], "destroy")
        self.assertIn("azurerm_virtual_network.spoke", self.stdout.getvalue())
        self.assertIn("FAIL", self.stdout.getvalue())

    def test_replace_exits_1(self):
        runner = FakeTofu(fixture("plan_replace.json"))
        self.assertEqual(self.run_check(runner), 1)

    def test_apply_failure_still_destroys_and_exits_3(self):
        runner = FakeTofu(fixture("plan_move_only.json"), fail_on={"apply"})
        code = self.run_check(runner)
        self.assertEqual(code, 3)
        self.assertEqual(runner.subcommands()[-1], "destroy")
        self.assertNotIn("plan", runner.subcommands())

    def test_plan_failure_still_destroys_and_exits_3(self):
        runner = FakeTofu(fixture("plan_move_only.json"), fail_on={"plan"})
        code = self.run_check(runner)
        self.assertEqual(code, 3)
        self.assertEqual(runner.subcommands()[-1], "destroy")

    def test_unparsable_show_output_exits_3_and_destroys(self):
        runner = FakeTofu("not json")
        code = self.run_check(runner)
        self.assertEqual(code, 3)
        self.assertEqual(runner.subcommands()[-1], "destroy")

    def test_destroy_failure_is_reported_loudly(self):
        runner = FakeTofu(fixture("plan_move_only.json"), fail_on={"destroy"})
        code = self.run_check(runner)
        self.assertEqual(code, 3)
        err = self.stderr.getvalue()
        self.assertIn("LEFTOVERS", err)
        self.assertIn("list_leftovers", err)

    def test_destroy_failure_keeps_workdir_with_state(self):
        runner = FakeTofu(fixture("plan_move_only.json"), fail_on={"destroy"})
        self.run_check(runner)
        kept = [
            c[2] for c in runner.calls if c[0] == "destroy"
        ][0]
        self.assertTrue((kept / "terraform.tfstate").is_file())
        self.addCleanup(
            lambda: __import__("shutil").rmtree(kept.parent, ignore_errors=True)
        )

    def test_workdir_removed_after_clean_run(self):
        runner = FakeTofu(fixture("plan_move_only.json"))
        self.run_check(runner)
        self.assertFalse(runner.calls[0][2].parent.exists())

    def test_backend_removed_in_copies_but_not_in_sources(self):
        runner = FakeTofu(fixture("plan_move_only.json"))
        self.run_check(runner)
        for sub in ("apply", "plan"):
            self.assertNotIn("backend", runner.backend_seen[sub])
        self.assertIn(
            'backend "http"', (self.src_from / "versions.tf").read_text()
        )
        self.assertIn(
            'backend "http"', (self.src_to / "versions.tf").read_text()
        )

    def test_sources_untouched_state_not_copied(self):
        runner = FakeTofu(fixture("plan_move_only.json"))
        self.run_check(runner)
        self.assertEqual(
            (self.src_from / "terraform.tfstate").read_text(),
            "SHOULD-NOT-BE-COPIED",
        )
        self.assertFalse((self.src_to / "tfplan").exists())

    def test_stale_source_state_is_not_used(self):
        # A leftover state file must not leak into the copy; apply starts from empty state.
        class Spy(FakeTofu):
            def __call__(self, argv, cwd):
                if argv[1] == "init" and not self.calls:
                    self.initial_state = (Path(cwd) / "terraform.tfstate").exists()
                return super().__call__(argv, cwd)

        runner = Spy(fixture("plan_move_only.json"))
        self.run_check(runner)
        self.assertFalse(runner.initial_state)

    def test_vars_are_passed_to_apply_plan_and_destroy(self):
        var_file = self.root / "my.tfvars"
        var_file.write_text('participant = "00"\n')
        runner = FakeTofu(fixture("plan_move_only.json"))
        code = self.run_check(
            runner,
            ["--var-file", str(var_file), "--var", "participant=00"],
        )
        self.assertEqual(code, 0, self.stderr.getvalue())
        for sub, argv, _cwd in runner.calls:
            if sub in ("apply", "plan", "destroy"):
                self.assertIn("-var-file=%s" % var_file.resolve(), argv)
                self.assertIn("-var=participant=00", argv)
            else:
                self.assertNotIn("-var=participant=00", argv)

    def test_relative_var_file_is_made_absolute(self):
        runner = FakeTofu(fixture("plan_move_only.json"))
        with tempfile.TemporaryDirectory() as cwd:
            (Path(cwd) / "rel.tfvars").write_text("")
            import os

            old = os.getcwd()
            os.chdir(cwd)
            try:
                self.run_check(runner, ["--var-file", "rel.tfvars"])
            finally:
                os.chdir(old)
        apply_argv = [c[1] for c in runner.calls if c[0] == "apply"][0]
        flags = [a for a in apply_argv if a.startswith("-var-file=")]
        self.assertEqual(len(flags), 1)
        self.assertTrue(Path(flags[0].split("=", 1)[1]).is_absolute())

    def test_missing_var_file_exits_2_without_running_tofu(self):
        runner = FakeTofu(fixture("plan_move_only.json"))
        code = self.run_check(runner, ["--var-file", "/nonexistent/x.tfvars"])
        self.assertEqual(code, 2)
        self.assertEqual(runner.calls, [])

    def test_missing_lab_dir_exits_2(self):
        runner = FakeTofu(fixture("plan_move_only.json"))
        code = migration_check.main(
            ["--from", str(self.root / "nope"), "--to", str(self.src_to)],
            runner=runner,
            stdout=self.stdout,
            stderr=self.stderr,
        )
        self.assertEqual(code, 2)
        self.assertEqual(runner.calls, [])

    def test_malformed_var_is_rejected(self):
        runner = FakeTofu(fixture("plan_move_only.json"))
        code = self.run_check(runner, ["--var", "novalue"])
        self.assertEqual(code, 2)

    def test_no_shell_argv_lists(self):
        runner = FakeTofu(fixture("plan_move_only.json"))
        self.run_check(runner)
        for _sub, argv, _cwd in runner.calls:
            self.assertIsInstance(argv, list)
            self.assertEqual(argv[0], TOFU)


def workdir_from(stderr_text):
    match = re.search(r"(\S*migration-check-\S+)", stderr_text)
    return Path(match.group(1)) if match else None


class TestFixRound1(MigrationCheckBase):
    def cleanup_workdir(self):
        workdir = workdir_from(self.stderr.getvalue())
        if workdir:
            self.addCleanup(shutil.rmtree, workdir, True)
        return workdir

    # I1: workdir announced at start, signals run the destroy path
    def test_workdir_is_printed_at_start(self):
        runner = FakeTofu(fixture("plan_move_only.json"))
        seen = {}

        class Spy(FakeTofu):
            def __call__(spy, argv, cwd):
                if "workdir" not in seen:
                    seen["workdir"] = workdir_from(self.stderr.getvalue())
                return super().__call__(argv, cwd)

        runner = Spy(fixture("plan_move_only.json"))
        self.run_check(runner)
        self.assertIsNotNone(seen["workdir"])
        self.assertEqual(runner.calls[0][2].parent, seen["workdir"])
        self.assertIn("state", self.stderr.getvalue().lower())

    def test_signal_handlers_installed_during_run_and_restored(self):
        before = {
            s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGHUP)
        }
        during = {}

        class Spy(FakeTofu):
            def __call__(spy, argv, cwd):
                for s in before:
                    during[s] = signal.getsignal(s)
                return super().__call__(argv, cwd)

        self.run_check(Spy(fixture("plan_move_only.json")))
        for s, old in before.items():
            self.assertNotEqual(during[s], old)
            self.assertTrue(callable(during[s]))
            self.assertEqual(signal.getsignal(s), old)

    def test_handlers_restored_also_after_usage_error(self):
        before = signal.getsignal(signal.SIGTERM)
        self.run_check(FakeTofu("{}"), ["--var", "novalue"])
        self.assertEqual(signal.getsignal(signal.SIGTERM), before)

    def test_sigterm_during_apply_still_destroys(self):
        class Killed(FakeTofu):
            def __call__(spy, argv, cwd):
                if argv[1] == "apply":
                    spy.calls.append(("apply", list(argv), Path(cwd)))
                    os.kill(os.getpid(), signal.SIGTERM)
                    return 0, "", ""
                return super().__call__(argv, cwd)

        runner = Killed(fixture("plan_move_only.json"))
        code = self.run_check(runner)
        self.assertEqual(code, 3)
        self.assertEqual(runner.subcommands()[-1], "destroy")
        self.assertNotIn("plan", runner.subcommands())

    def test_sighup_during_apply_still_destroys(self):
        class Killed(FakeTofu):
            def __call__(spy, argv, cwd):
                if argv[1] == "apply":
                    spy.calls.append(("apply", list(argv), Path(cwd)))
                    os.kill(os.getpid(), signal.SIGHUP)
                    return 0, "", ""
                return super().__call__(argv, cwd)

        runner = Killed(fixture("plan_move_only.json"))
        self.assertEqual(self.run_check(runner), 3)
        self.assertEqual(runner.subcommands()[-1], "destroy")

    # I2: leftover hint after timeout or interrupt in apply or destroy
    def test_timeout_in_apply_prints_leftover_hint(self):
        runner = FakeTofu(fixture("plan_move_only.json"), code_on={"apply": 124})
        code = self.run_check(
            runner, ["--var", "resource_group_name=rg-course-00"]
        )
        self.assertEqual(code, 3)
        err = self.stderr.getvalue()
        self.assertIn("list_leftovers", err)
        self.assertIn("resource_group_name", err)
        self.assertIn("rg-course-00", err)
        self.assertEqual(runner.subcommands()[-1], "destroy")

    def test_timeout_in_destroy_prints_leftover_hint(self):
        runner = FakeTofu(
            fixture("plan_move_only.json"), code_on={"destroy": 124}
        )
        self.assertEqual(self.run_check(runner), 3)
        self.assertIn("list_leftovers", self.stderr.getvalue())
        self.cleanup_workdir()

    def test_interrupt_in_apply_prints_leftover_hint(self):
        runner = FakeTofu(
            fixture("plan_move_only.json"), raise_on={"apply": KeyboardInterrupt()}
        )
        code = self.run_check(runner)
        self.assertEqual(code, 3)
        self.assertIn("list_leftovers", self.stderr.getvalue())
        self.assertEqual(runner.subcommands()[-1], "destroy")

    def test_interrupt_in_destroy_prints_leftover_hint(self):
        runner = FakeTofu(
            fixture("plan_move_only.json"),
            raise_on={"destroy": KeyboardInterrupt()},
        )
        self.assertEqual(self.run_check(runner), 3)
        self.assertIn("list_leftovers", self.stderr.getvalue())
        self.cleanup_workdir()

    def test_plain_failure_in_plan_has_no_leftover_hint(self):
        runner = FakeTofu(fixture("plan_move_only.json"), fail_on={"plan"})
        self.run_check(runner)
        err = self.stderr.getvalue()
        self.assertNotIn("LEFTOVERS", err)
        self.assertNotIn("HINT", err)
        self.assertNotIn("list_leftovers", err)

    # M1 at run level
    def test_plan_json_without_format_version_exits_3(self):
        runner = FakeTofu("{}")
        self.assertEqual(self.run_check(runner), 3)
        self.assertEqual(runner.subcommands()[-1], "destroy")

    # M2: OSError maps to exit 3
    def test_missing_state_after_apply_exits_3_and_destroys(self):
        class NoState(FakeTofu):
            def __call__(spy, argv, cwd):
                if argv[1] == "apply":
                    spy.calls.append(("apply", list(argv), Path(cwd)))
                    return 0, "", ""
                return super().__call__(argv, cwd)

        runner = NoState(fixture("plan_move_only.json"))
        self.assertEqual(self.run_check(runner), 3)
        self.assertEqual(runner.subcommands()[-1], "destroy")

    def test_runner_oserror_in_apply_exits_3_and_destroys(self):
        runner = FakeTofu(
            fixture("plan_move_only.json"),
            raise_on={"apply": PermissionError("denied")},
        )
        self.assertEqual(self.run_check(runner), 3)
        self.assertEqual(runner.subcommands()[-1], "destroy")

    def test_runner_oserror_in_destroy_prints_leftovers(self):
        runner = FakeTofu(
            fixture("plan_move_only.json"),
            raise_on={"destroy": OSError("disk")},
        )
        self.assertEqual(self.run_check(runner), 3)
        err = self.stderr.getvalue()
        self.assertIn("LEFTOVERS", err)
        self.assertIn("list_leftovers", err)
        self.cleanup_workdir()

    # M3: copy failure must not leave the temp dir behind
    def test_prepare_copy_failure_cleans_up(self):
        real = migration_check.prepare_copy
        calls = []

        def flaky(source, destination):
            calls.append(destination)
            if len(calls) == 2:
                raise OSError("copy failed")
            return real(source, destination)

        runner = FakeTofu(fixture("plan_move_only.json"))
        with mock.patch.object(migration_check, "prepare_copy", flaky):
            code = self.run_check(runner)
        self.assertEqual(code, 3)
        self.assertEqual(runner.calls, [])
        self.assertFalse(Path(calls[0]).parent.exists())


if __name__ == "__main__":
    unittest.main()
