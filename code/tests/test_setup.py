"""Tests of setup.py that need no Azure and no GitLab."""
import builtins
import datetime
import importlib.util
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SETUP = Path(__file__).resolve().parents[2] / "setup.py"
spec = importlib.util.spec_from_file_location("setup_wizard", SETUP)
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


class Answers(unittest.TestCase):
    def test_cidrs_accept_addresses_and_narrow_ranges(self):
        self.assertEqual(setup.p_cidrs("203.0.113.10, 198.51.100.0/24"), ["203.0.113.10/32", "198.51.100.0/24"])

    def test_cidrs_reject_broad_private_and_malformed(self):
        for value in ("203.0.113.0/23", "0.0.0.0/0", "10.0.0.1", "203.0.113.10/33", "gitlab", "203.0.113.1/24"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                setup.p_cidrs(value)

    def test_url_needs_https_and_no_path(self):
        self.assertEqual(setup.p_url("https://gitlab.example.com/"), "https://gitlab.example.com")
        for value in ("http://gitlab.example.com", "https://gitlab.example.com/group", "gitlab.example.com"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                setup.p_url(value)

    def test_emails(self):
        self.assertEqual(setup.p_emails("a@example.com, b@example.org"), ["a@example.com", "b@example.org"])
        for value in ("", "a@example", "a b@example.com", "a@example.com,<b@example.com>"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                setup.p_emails(value)

    def test_names_and_slugs(self):
        self.assertEqual(setup.p_slug("gitlab"), "gitlab")
        for value in ("GitLab", "g", "git-lab", "1gitlab", "averyverylongname"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                setup.p_slug(value)
        for value in ("Doe, Jane", 'Jane "J" Doe', "<b>"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                setup.p_text(value)

    def test_time_number_date(self):
        self.assertEqual(setup.p_hhmm("2000"), "2000")
        self.assertRaises(ValueError, setup.p_hhmm, "2400")
        self.assertEqual(setup.p_int(1, 30)("12"), 12)
        self.assertRaises(ValueError, setup.p_int(1, 30), "31")
        tomorrow = (datetime.date.today() + datetime.timedelta(days=1)).isoformat()
        self.assertEqual(setup.p_future_date(tomorrow), tomorrow)
        self.assertRaises(ValueError, setup.p_future_date, datetime.date.today().isoformat())

    def test_tenant(self):
        self.assertEqual(setup.p_tenant("contoso.onmicrosoft.com"), "contoso.onmicrosoft.com")
        self.assertEqual(setup.p_tenant("00000000-0000-0000-0000-000000000000"), "00000000-0000-0000-0000-000000000000")
        self.assertRaises(ValueError, setup.p_tenant, "contoso")


class Plan(unittest.TestCase):
    def test_counts(self):
        plan = {"resource_changes": [
            {"change": {"actions": ["create"]}},
            {"change": {"actions": ["create"]}},
            {"change": {"actions": ["update"]}},
            {"change": {"actions": ["delete", "create"]}},
            {"change": {"actions": ["no-op"]}},
            {"change": {"actions": ["read"]}},
        ]}
        self.assertEqual(setup.plan_counts(plan), {"add": 3, "change": 1, "destroy": 1})


class Participants(unittest.TestCase):
    def write(self, text):
        handle = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False)
        handle.write(text)
        handle.close()
        self.addCleanup(os.unlink, handle.name)
        return handle.name

    def test_round_trip(self):
        rows = [("00", "Trainer", "t@example.com"), ("01", "Jane Doe", "jane@example.com")]
        self.assertEqual(setup.read_participants(self.write(setup.participants_csv(rows))), rows)

    def test_header_is_optional(self):
        path = self.write("01,Jane Doe,jane@example.com\n00,Trainer,t@example.com\n")
        self.assertEqual([r[0] for r in setup.read_participants(path)], ["00", "01"])

    def test_rejects_bad_rows(self):
        for text in ("01,Jane,jane@example.com\n",                      # no 00
                     "00,T,t@example.com\n1,Jane,jane@example.com\n",   # nn not two digits
                     "00,T,t@example.com\n01,Jane,jane\n",              # e-mail
                     "00,T,t@example.com\n01,Jane\n",                   # columns
                     "00,T,t@example.com\n00,U,u@example.com\n"):       # duplicate
            with self.subTest(text=text), self.assertRaises(ValueError):
                setup.read_participants(self.write(text))

    def test_batches(self):
        self.assertEqual(setup.batches(["00", "01", "02", "03", "04", "05", "06"], 5),
                         [["00", "01", "02", "03", "04"], ["05", "06"]])


class ServerScript(unittest.TestCase):
    def test_is_valid_shell_and_runs_each_ruby_file(self):
        script = setup.server_script("puts 'one'\n", "puts \"two $HOME\"\n")
        subprocess.run(["sh", "-n"], input=script, text=True, check=True)
        self.assertEqual(script.count('gitlab-rails runner "$dir/script.rb"'), 2)
        self.assertIn("<<'RUBY_EOF'", script)  # quoted: no shell expansion inside the Ruby code


class Prompts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = setup.State(Path(tmp.name) / "state.json")

    def answer(self, *lines):
        return mock.patch.object(builtins, "input", side_effect=list(lines))

    def test_ask_retries_until_valid_and_saves(self):
        with self.answer("not-an-ip", "203.0.113.10"), mock.patch.object(setup, "say"):
            value = setup.ask(self.state, "admin", "Q", parse=setup.p_cidrs)
        self.assertEqual(value, ["203.0.113.10/32"])
        self.assertEqual(setup.State(self.state.path).a["admin"], ["203.0.113.10/32"])
        self.assertEqual(stat.S_IMODE(self.state.path.stat().st_mode), 0o600)

    def test_enter_keeps_saved_answer_and_dash_clears_optional(self):
        self.state.a["extra"] = ["203.0.113.10/32"]
        with self.answer(""):
            self.assertEqual(setup.ask(self.state, "extra", "Q", parse=setup.p_cidrs, allow_empty=True),
                             ["203.0.113.10/32"])
        with self.answer("-"):
            self.assertEqual(setup.ask(self.state, "extra", "Q", parse=setup.p_cidrs, allow_empty=True), [])

    def test_required_answer_cannot_be_empty(self):
        with self.answer("", "gitlab"), mock.patch.object(setup, "say"):
            self.assertEqual(setup.ask(self.state, "project", "Q", parse=setup.p_slug), "gitlab")

    def test_choose_and_confirm(self):
        with self.answer("3", "2"), mock.patch.object(setup, "say"):
            self.assertEqual(setup.choose(self.state, "mode", "Q", [("new", "a"), ("existing", "b")], "new"),
                             "existing")
        with self.answer(""), mock.patch.object(setup, "say"):
            self.assertEqual(setup.choose(self.state, "mode", "Q", [("new", "a"), ("existing", "b")], "new"),
                             "existing")
        with self.answer("maybe", "n"), mock.patch.object(setup, "say"):
            self.assertFalse(setup.confirm("Q"))
        with self.answer(""):
            self.assertTrue(setup.confirm("Q"))

    def test_input_end_stops(self):
        with mock.patch.object(builtins, "input", side_effect=EOFError), self.assertRaises(setup.Stop):
            setup.ask(self.state, "project", "Q")


class Removal(unittest.TestCase):
    def test_parts_run_in_fixed_order(self):
        self.assertEqual(setup.parse_parts("5, 1"), ["accounts", "azure"])
        self.assertEqual(setup.parse_parts("6"), ["accounts", "projects", "groups", "templates", "azure"])
        for raw in ("", "0", "7", "all"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                setup.parse_parts(raw)

    def test_unmark_forgets_steps_and_their_parts(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = setup.State(Path(tmp) / "state.json")
            state.done = ["azure_apply", "templates", "templates:runner plan", "course:labs", "course_azure"]
            state.unmark("templates", "templates:", "course_azure")
            self.assertEqual(setup.State(state.path).done, ["azure_apply", "course:labs"])

    def test_backend_block_has_the_address_and_no_password(self):
        base = "https://gitlab.example.com/api/v4/projects/7/terraform/state/default"
        block = setup.BACKEND.format(base=base)
        self.assertIn(f'address        = "{base}"', block)
        self.assertIn(f'lock_address   = "{base}/lock"', block)
        self.assertIn('username       = "api"', block)
        self.assertNotIn("password =", block)

    def test_unknown_argument_shows_usage(self):
        with mock.patch.object(setup.sys, "argv", ["setup.py", "destroy"]), mock.patch.object(setup, "say"):
            self.assertEqual(setup.main(), 2)


class GitLabCalls(unittest.TestCase):
    """Wizard.gitlab: reads are retried on a network error, writes are not, and errors stop cleanly."""

    @classmethod
    def setUpClass(cls):
        import sys
        sys.path.insert(0, str(setup.GITLAB_DIR))
        import gitlab_setup
        cls.error = gitlab_setup.SetupError
        cls.api = gitlab_setup.GitLab

    def call(self, method, responses):
        calls = []

        def request(_api, verb, path, data=None):
            calls.append((verb, path))
            outcome = responses.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        wizard = setup.Wizard.__new__(setup.Wizard)
        wizard.token = "test-token"
        with mock.patch.object(setup.Wizard, "gitlab_url", return_value="https://gitlab.test"), \
                mock.patch.object(self.api, "request", request), mock.patch.object(setup.time, "sleep"):
            try:
                return wizard.gitlab(method, "/groups/7"), calls
            except setup.Stop as stop:
                return stop, calls

    def test_a_read_is_retried_after_a_network_error(self):
        result, calls = self.call("GET", [self.error("timed out"), (200, {"id": 7})])
        self.assertEqual(result, {"id": 7})
        self.assertEqual(len(calls), 2)

    def test_a_write_is_not_retried_and_stops_cleanly(self):
        result, calls = self.call("DELETE", [self.error("timed out")])
        self.assertIsInstance(result, setup.Stop)
        self.assertEqual(len(calls), 1)
        self.assertNotIn("test-token", str(result))

    def test_three_failed_reads_stop(self):
        result, calls = self.call("GET", [self.error("timed out")] * 3)
        self.assertIsInstance(result, setup.Stop)
        self.assertEqual(len(calls), 3)


class Delete(unittest.TestCase):
    """Wizard.delete with GitLab's delayed deletion."""

    def run_delete(self, kind, replies):
        calls = []

        def gitlab(method, path, data=None, ok=None):
            calls.append((method, path))
            return replies.pop(0)

        wizard = setup.Wizard.__new__(setup.Wizard)
        with mock.patch.object(wizard, "gitlab", gitlab), mock.patch.object(setup, "say") as said, \
                mock.patch.object(setup.time, "sleep"):
            wizard.delete(kind, "grp")
        return calls, " ".join(str(c) for c in said.call_args_list)

    def test_a_marked_top_level_group_is_left_to_gitlab(self):
        mark = {"id": 20, "full_path": "grp-deletion_scheduled-20", "parent_id": None,
                "marked_for_deletion_on": "2026-12-09"}
        calls, said = self.run_delete("groups", [{"id": 20, "parent_id": None}, {}, mark])
        self.assertEqual([m for m, _ in calls], ["GET", "DELETE", "GET"])
        self.assertIn("marked for deletion as grp-deletion_scheduled-20", said)

    def test_a_marked_project_is_removed_for_good_once(self):
        mark = {"id": 5, "path_with_namespace": "grp-deletion_scheduled-5", "marked_for_deletion_at": "x"}
        calls, said = self.run_delete("projects", [{"id": 5}, {}, mark, {}, mark, {"message": "404"}])
        permanent = [p for m, p in calls if m == "DELETE" and "permanently_remove" in p]
        self.assertEqual(len(permanent), 1)
        self.assertIn("deleted", said)

    def test_missing_is_reported(self):
        calls, said = self.run_delete("groups", [{"message": "404 Group Not Found"}])
        self.assertEqual(len(calls), 1)
        self.assertIn("not there", said)


class CourseEnv(unittest.TestCase):
    """course_env still works once the Azure base is removed (a later remove run needs it)."""

    def env(self, outputs, new_gitlab):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        wizard = setup.Wizard.__new__(setup.Wizard)
        wizard.s = mock.Mock(a={"subscription_id": "s", "tenant_id": "t", "template_group": "g",
                                "gitlab_url": "https://gitlab.test"})
        with mock.patch.object(setup.Wizard, "new_gitlab", new_gitlab), \
                mock.patch.object(wizard, "outputs", return_value=outputs), \
                mock.patch.object(setup, "WORK", Path(tmp.name)), mock.patch.dict(os.environ):
            return wizard.course_env()

    def test_without_azure_outputs_the_runner_values_are_left_out(self):
        env = self.env({}, new_gitlab=False)
        self.assertEqual(env["GITLAB_URL"], "https://gitlab.test")
        self.assertNotIn("RUNNER_VM_RG", env)

    def test_a_removed_new_gitlab_has_no_url(self):
        env = self.env({}, new_gitlab=True)
        self.assertNotIn("GITLAB_URL", env)
        self.assertNotIn("GITLAB_VM_NAME", env)


class Migrate(unittest.TestCase):
    """Moving the state back from GitLab still needs the token to read the GitLab copy."""

    def test_moving_back_passes_the_token_to_init(self):
        wizard = setup.Wizard.__new__(setup.Wizard)
        wizard.s = mock.Mock(a={"remote_state": {"azure": True}, "template_group": "g"})
        inits = []

        def tofu(_stack, *args, env=None, **_kwargs):
            if args[0] == "init":
                inits.append(env)
            return mock.Mock(stdout="a\nb\n")

        with mock.patch.object(wizard, "tofu", tofu), mock.patch.object(wizard, "get_token", return_value="tok"), \
                mock.patch.object(setup, "say"):
            wizard.migrate(setup.AZURE_STACK, to_gitlab=False)
        self.assertEqual([env.get("TF_HTTP_PASSWORD") for env in inits], ["tok"])
        self.assertFalse(wizard.s.a["remote_state"]["azure"])


class Resume(unittest.TestCase):
    """A stopped run continues at the step that stopped; finished steps are not run again."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.calls = []
        self.fail_at = "two"

        def step(name):
            def func(wizard):
                self.calls.append(name)
                if name == self.fail_at:
                    raise setup.Stop("boom")
            return func
        self.steps = [(n, n, step(n)) for n in ("one", "two", "three")]

    def run_main(self, *answers):
        with mock.patch.object(setup, "WORK", self.work), mock.patch.object(setup, "STEPS", self.steps), \
                mock.patch.object(setup, "ALWAYS", set()), mock.patch.object(setup, "say"), \
                mock.patch.object(setup.Wizard, "summary"), mock.patch.object(setup.sys, "argv", ["setup.py"]), \
                mock.patch.object(builtins, "input", side_effect=list(answers)):
            return setup.main()

    def test_continue_after_stop(self):
        self.assertEqual(self.run_main(), 1)
        self.assertEqual(self.calls, ["one", "two"])
        self.fail_at = None
        self.assertEqual(self.run_main("y"), 0)
        self.assertEqual(self.calls, ["one", "two", "two", "three"])

    def test_start_over(self):
        self.run_main()
        self.fail_at = None
        self.calls.clear()
        self.assertEqual(self.run_main("n"), 0)
        self.assertEqual(self.calls, ["one", "two", "three"])

    def test_finished_run_asks_before_running_again(self):
        self.fail_at = None
        self.run_main()
        self.calls.clear()
        self.assertEqual(self.run_main("n"), 0)
        self.assertEqual(self.calls, [])

    def test_finish_ends_normally(self):
        self.fail_at = None
        self.steps[1] = ("two", "two", lambda wizard: (_ for _ in ()).throw(setup.Finish("enough")))
        self.assertEqual(self.run_main(), 0)
        self.assertEqual(self.calls, ["one"])


if __name__ == "__main__":
    unittest.main()
