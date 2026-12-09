import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "checks"))

import check_labs  # noqa: E402

TOFU = "/opt/fake/tofu"
TFLINT = "/opt/fake/tflint"
CHECKOV = "/opt/fake/checkov"
TFLINT_CONFIG = "/cfg/.tflint.hcl"
CHECKOV_CONFIG = "/cfg/.checkov.yaml"


def make_tree(root, entries):
    for rel in entries:
        path = Path(root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# placeholder\n")


def tools():
    return check_labs.Tools(
        tofu=TOFU,
        tflint=TFLINT,
        tflint_config=TFLINT_CONFIG,
        checkov=CHECKOV,
        checkov_config=CHECKOV_CONFIG,
    )


class RecordingRunner:
    """Fake runner: records calls, fails argv lists matching `fail_on`."""

    def __init__(self, fail_on=None):
        self.calls = []
        self.fail_on = fail_on or []

    def __call__(self, argv, cwd):
        self.calls.append((list(argv), str(cwd)))
        for needle in self.fail_on:
            if needle in argv:
                return 1, "simulated failure"
        return 0, "ok"


class DiscoveryTest(unittest.TestCase):
    def test_discovers_lab_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_tree(
                tmp,
                [
                    "basics/01-x/solution/main.tf",
                    "basics/06-merge-request/README.md",
                    "extra/02-y/start/main.tf",
                    "03-top-level/start/main.tf",
                    "setup/check.sh",
                ],
            )
            labs = check_labs.discover_labs(Path(tmp))
            found = [(lab.name, [f.kind for f in lab.folders]) for lab in labs]
            self.assertEqual(
                found, [("basics/01-x", ["solution"]), ("extra/02-y", ["start"])]
            )

    def test_lab_filter_selects_by_number_in_both_groups(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_tree(
                tmp,
                [
                    "basics/01-x/solution/main.tf",
                    "basics/02-y/start/main.tf",
                    "extra/02-z/start/main.tf",
                ],
            )
            labs = check_labs.discover_labs(Path(tmp), only="02")
            self.assertEqual(
                [lab.name for lab in labs], ["basics/02-y", "extra/02-z"]
            )

    def test_lab_filter_with_group_selects_one_lab(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_tree(
                tmp, ["basics/02-y/start/main.tf", "extra/02-z/start/main.tf"]
            )
            labs = check_labs.discover_labs(Path(tmp), only="extra/02")
            self.assertEqual([lab.name for lab in labs], ["extra/02-z"])

    def test_bad_lab_filter_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_tree(tmp, ["basics/02-y/start/main.tf"])
            with self.assertRaises(ValueError):
                check_labs.discover_labs(Path(tmp), only="other/02")


class CommandListTest(unittest.TestCase):
    def test_command_list_for_solution_includes_test_tflint_checkov(self):
        cmds = check_labs.build_commands("solution", tools())
        steps = [c.step for c in cmds]
        self.assertEqual(
            steps, ["fmt", "init", "validate", "test", "tflint", "checkov"]
        )
        by_step = {c.step: c.argv for c in cmds}
        self.assertEqual(by_step["fmt"], [TOFU, "fmt", "-check", "-recursive"])
        self.assertEqual(by_step["init"], [TOFU, "init", "-backend=false"])
        self.assertEqual(by_step["validate"], [TOFU, "validate"])
        self.assertEqual(by_step["test"], [TOFU, "test"])
        self.assertEqual(by_step["tflint"], [TFLINT, "--config", TFLINT_CONFIG])
        self.assertEqual(
            by_step["checkov"],
            [CHECKOV, "-d", ".", "--config-file", CHECKOV_CONFIG],
        )

    def test_start_folder_skips_test_tflint_checkov(self):
        steps = [c.step for c in check_labs.build_commands("start", tools())]
        self.assertEqual(steps, ["fmt", "init", "validate"])

    def test_unknown_folder_kind_is_rejected(self):
        with self.assertRaises(ValueError):
            check_labs.build_commands("other", tools())


class RunTest(unittest.TestCase):
    def run_main(self, tmp, runner, extra=None):
        results = Path(tmp) / "results.json"
        out = io.StringIO()
        err = io.StringIO()
        argv = [
            "--labs-root", str(Path(tmp) / "labs"),
            "--results", str(results),
            "--tofu", TOFU,
            "--tflint", TFLINT,
            "--tflint-config", TFLINT_CONFIG,
            "--checkov", CHECKOV,
            "--checkov-config", CHECKOV_CONFIG,
        ] + (extra or [])
        code = check_labs.main(argv, runner=runner, stdout=out, stderr=err)
        return code, out.getvalue(), err.getvalue()

    def test_exit_code_zero_when_all_steps_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_tree(
                tmp,
                ["labs/basics/01-x/solution/main.tf", "labs/basics/01-x/start/main.tf"],
            )
            code, out, _ = self.run_main(tmp, RecordingRunner())
            self.assertEqual(code, 0)
            self.assertIn("basics/01-x", out)

    def test_bad_lab_argument_exits_with_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_tree(tmp, ["labs/basics/01-x/start/main.tf"])
            code, _, err = self.run_main(tmp, RecordingRunner(), ["--lab", "1"])
            self.assertEqual(code, 2)
            self.assertIn("--lab", err)

    def test_exit_code_nonzero_when_any_step_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_tree(tmp, ["labs/basics/01-x/solution/main.tf"])
            runner = RecordingRunner(fail_on=[TFLINT])
            code, out, err = self.run_main(tmp, runner)
            self.assertNotEqual(code, 0)
            self.assertIn("FAIL", out)
            self.assertIn("simulated failure", err)

    def test_failed_init_skips_validate_and_test_and_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_tree(tmp, ["labs/basics/01-x/solution/main.tf"])
            runner = RecordingRunner(fail_on=["init"])
            code, _, _ = self.run_main(tmp, runner)
            self.assertNotEqual(code, 0)
            ran = [argv[1] for argv, _ in runner.calls if argv[0] == TOFU]
            self.assertNotIn("validate", ran)
            self.assertNotIn("test", ran)

    def test_no_labs_found_is_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "labs").mkdir()
            code, _, err = self.run_main(tmp, RecordingRunner())
            self.assertNotEqual(code, 0)
            self.assertIn("no labs", err.lower())

    def test_runner_gets_argument_lists_and_folder_as_cwd(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_tree(tmp, ["labs/basics/01-x/start/main.tf"])
            runner = RecordingRunner()
            self.run_main(tmp, runner)
            for argv, cwd in runner.calls:
                self.assertIsInstance(argv, list)
                self.assertTrue(cwd.endswith("01-x/start"))


class SandboxColumnTest(unittest.TestCase):
    def test_sandbox_column_reads_results_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "results.json"
            path.write_text(
                json.dumps(
                    {
                        "01-x": {"apply_destroy": "2026-12-01"},
                        "02-y": {"apply_destroy": None},
                    }
                )
            )
            results = check_labs.load_results(path)
            self.assertEqual(check_labs.sandbox_date(results, "01-x"), "2026-12-01")
            self.assertEqual(check_labs.sandbox_date(results, "02-y"), "never")
            self.assertEqual(check_labs.sandbox_date(results, "03-z"), "never")

    def test_missing_results_file_means_never(self):
        results = check_labs.load_results(Path("/nonexistent/results.json"))
        self.assertEqual(check_labs.sandbox_date(results, "01-x"), "never")

    def test_table_row_shows_sandbox_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_tree(tmp, ["labs/basics/01-x/solution/main.tf"])
            (Path(tmp) / "results.json").write_text(
                json.dumps({"basics/01-x": {"apply_destroy": "2026-12-01"}})
            )
            out = io.StringIO()
            code = check_labs.main(
                [
                    "--labs-root", str(Path(tmp) / "labs"),
                    "--results", str(Path(tmp) / "results.json"),
                    "--tofu", TOFU, "--tflint", TFLINT,
                    "--tflint-config", TFLINT_CONFIG,
                    "--checkov", CHECKOV, "--checkov-config", CHECKOV_CONFIG,
                ],
                runner=RecordingRunner(),
                stdout=out,
                stderr=io.StringIO(),
            )
            self.assertEqual(code, 0)
            self.assertIn("2026-12-01", out.getvalue())


if __name__ == "__main__":
    unittest.main()
