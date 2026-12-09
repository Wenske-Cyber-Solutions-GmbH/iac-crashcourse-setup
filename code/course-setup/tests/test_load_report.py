import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CHECKS = REPO / "checks"


def pipeline(nn, pid, queue, run, status="success", finished=True):
    """Fictional pipeline created at 10:00:00, queued `queue` s, running `run` s."""
    def stamp(seconds):
        return f"2026-12-01T{10 + seconds // 3600:02d}:{seconds % 3600 // 60:02d}:{seconds % 60:02d}Z"

    return {
        "id": pid,
        "nn": nn,
        "status": status,
        "created_at": stamp(0),
        "started_at": stamp(queue) if queue is not None else None,
        "finished_at": stamp(queue + run) if finished else None,
    }


class ReportCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def report(self, content, *args):
        path = self.dir / "pipelines.json"
        path.write_text(content if isinstance(content, str) else json.dumps(content))
        return subprocess.run(
            [sys.executable, str(CHECKS / "load_report.py"), str(path), *args],
            capture_output=True,
            text=True,
        )


class ReportTests(ReportCase):
    def test_report_flags_pipeline_over_600s(self):
        result = self.report([pipeline("01", 1, 30, 120), pipeline("02", 2, 400, 250)])
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("02#2: total 650 s exceeds 600 s", result.stdout)
        self.assertIn("slowest: 02#2 total 650 s", result.stdout)

    def test_report_passes_under_target(self):
        result = self.report([pipeline("01", 1, 30, 120), pipeline("02", 2, 90, 200)])
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("RESULT: OK", result.stdout)
        self.assertIn("slowest: 02#2 total 290 s", result.stdout)
        self.assertIn("30", result.stdout)

    def test_exactly_600s_passes(self):
        result = self.report([pipeline("01", 1, 100, 500)])
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_report_prints_queue_and_run_time_per_pipeline(self):
        result = self.report([pipeline("07", 5, 45, 130)])
        row = [line for line in result.stdout.splitlines() if line.startswith("07#5")][0]
        self.assertEqual(row.split(), ["07#5", "success", "45", "130", "175"])

    def test_running_and_pending_pipelines_are_failures(self):
        result = self.report(
            [
                pipeline("01", 1, 30, 100),
                pipeline("02", 2, 20, 0, status="running", finished=False),
                pipeline("03", 3, None, 0, status="pending", finished=False),
            ]
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("02#2: not finished (status running)", result.stdout)
        self.assertIn("03#3: not finished (status pending)", result.stdout)

    def test_failed_pipeline_is_a_failure(self):
        result = self.report([pipeline("01", 1, 30, 100, status="failed")])
        self.assertEqual(result.returncode, 1)
        self.assertIn("01#1: status failed", result.stdout)

    def test_manual_pipeline_counts_as_finished(self):
        result = self.report([pipeline("01", 1, 30, 100, status="manual")])
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_missing_participant_fails_with_expect(self):
        result = self.report([pipeline("01", 1, 30, 100), pipeline("02", 2, 30, 100)], "--expect", "3")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("only 2 of 3 participants have a pipeline", result.stdout)

    def test_all_participants_present_passes_with_expect(self):
        result = self.report([pipeline("01", 1, 30, 100), pipeline("02", 2, 30, 100)], "--expect", "2")
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_epoch_second_timestamps_are_accepted(self):
        rows = [{"nn": "01", "id": 1, "status": "success", "created_at": 1764583200,
                 "started_at": 1764583230, "finished_at": 1764583400}]
        result = self.report(rows)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("slowest: 01#1 total 200 s", result.stdout)

    def test_twelve_compact_rows_fit_the_output_limit(self):
        rows = [{"nn": f"{n:02d}", "id": 1764583200 % 100000 + n, "status": "success",
                 "created_at": 1764583200, "started_at": 1764583230, "finished_at": 1764583400}
                for n in range(1, 13)]
        self.assertLess(len(json.dumps(rows, separators=(",", ":"))), 3500)
        self.assertEqual(self.report(rows, "--expect", "12").returncode, 0)

    def test_custom_limit(self):
        result = self.report([pipeline("01", 1, 30, 100)], "--limit", "100")
        self.assertEqual(result.returncode, 1)

    def test_run_command_output_with_noise_is_accepted(self):
        text = "ok   open\npipelines=1\n" + json.dumps([pipeline("01", 1, 30, 100)]) + "\n"
        result = self.report(text)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_invalid_input_exits_2(self):
        for content in ("not json", "[]", '[{"id": 1}]', '[{"status": "success", "created_at": "yesterday"}]'):
            with self.subTest(content=content):
                result = self.report(content)
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn("error:", result.stderr)

    def test_missing_file_exits_2(self):
        result = subprocess.run(
            [sys.executable, str(CHECKS / "load_report.py"), str(self.dir / "absent.json")],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 2)


class RenderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def render(self, *args):
        out = self.dir / "load.rb"
        result = subprocess.run(
            [sys.executable, str(CHECKS / "render_load_test.py"), "--out", str(out), *args],
            capture_output=True,
            text=True,
        )
        return result, out

    def test_default_is_twelve_participants(self):
        result, out = self.render("--mode", "open")
        self.assertEqual(result.returncode, 0, result.stderr)
        text = out.read_text()
        self.assertIn("PARTICIPANTS = ['01', '02', '03', '04', '05', '06', '07', '08', '09', '10', '11', '12']", text)
        self.assertIn("MODE = 'open'", text)
        self.assertNotIn("__", text)

    def test_script_has_no_credentials(self):
        _, out = self.render("--mode", "cleanup")
        text = out.read_text().lower()
        for word in ("password", "token", "secret", "env[", "argv"):
            self.assertNotIn(word, text, word)

    def test_invalid_numbers_are_refused(self):
        for value in ("1,2", "01,01", "01;02", "01,'x"):
            with self.subTest(value=value):
                result, out = self.render("--mode", "open", "--participants", value)
                self.assertEqual(result.returncode, 1)
                self.assertFalse(out.exists())

    def test_count_out_of_range_is_refused(self):
        for value in ("0", "100", "-1"):
            result, _ = self.render("--mode", "open", "--count", value)
            self.assertEqual(result.returncode, 1, value)

    def test_unknown_mode_is_refused(self):
        result, _ = self.render("--mode", "merge")
        self.assertNotEqual(result.returncode, 0)

    def test_refuses_output_inside_repository(self):
        result = subprocess.run(
            [sys.executable, str(CHECKS / "render_load_test.py"), "--mode", "open", "--out", str(REPO / "load.rb")],
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 1)
        self.assertFalse((REPO / "load.rb").exists())

    def test_trailing_newline_in_number_is_refused(self):
        result, _ = self.render("--mode", "open", "--participants", "01\n")
        self.assertEqual(result.returncode, 1)

    def test_report_queries_through_merge_request_and_fails_on_missing(self):
        _, out = self.render("--mode", "report", "--count", "2")
        text = out.read_text()
        self.assertIn("mr.all_pipelines", text)
        self.assertNotIn("all_pipelines.where(ref", text)
        self.assertNotIn("source:", text)
        self.assertIn("has no pipeline", text)
        self.assertIn("no load-test merge request", text)
        self.assertNotIn("no pipelines found", text)

    def test_report_scopes_to_current_run(self):
        _, out = self.render("--mode", "report")
        text = out.read_text()
        self.assertIn("order(:id).last", text)
        self.assertIn("created_at >= ?", text)

    def test_cleanup_never_touches_main(self):
        _, out = self.render("--mode", "cleanup")
        text = out.read_text()
        self.assertIn("raise \"invalid participant number", text)
        self.assertNotIn("merge_request.merge", text.lower())
        self.assertNotIn("MergeService", text)

    @unittest.skipUnless(shutil.which("ruby"), "ruby not installed")
    def test_rendered_scripts_are_valid_ruby(self):
        for mode in ("open", "report", "cleanup"):
            with self.subTest(mode=mode):
                _, out = self.render("--mode", mode, "--count", "3")
                result = subprocess.run(["ruby", "-c", str(out)], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
