"""Behaviour of the rendered remove_accounts.rb against the fake GitLab."""
import unittest

from harness import P00, P01, FakeGitLabCase, accounts_world, course_user, needs_ruby, render

MEMBERS_00 = [{"user": "course-00", "source": "iac-course/labs", "level": 20},
              {"user": "course-00", "source": "iac-course/state-00", "level": 40}]


@needs_ruby
class RemovalTests(FakeGitLabCase):
    """I7, N2, O1: removal is asynchronous; only matching course accounts are touched."""

    def remove(self, world, rows=(P00,)):
        return self.run_script(render(self.dir, "remove-accounts", rows), world)

    def test_removal_is_scheduled(self):
        run = self.remove(accounts_world(users=[course_user()], members=MEMBERS_00))
        self.assertEqual(run.code, 0, run.out)
        self.assertIn("scheduled course-00", run.lines)
        self.assertEqual(run.fails(), [])
        self.assertEqual(run.state["ghost"], ["course-00"])
        self.assertEqual(run.user("course-00")["state"], "blocked")
        self.assertEqual(run.memberships("course-00"), {})

    def test_already_blocked_account_is_scheduled(self):
        run = self.remove(accounts_world(users=[course_user(state="blocked")], members=MEMBERS_00))
        self.assertEqual(run.code, 0, run.out)
        self.assertTrue(any(line.startswith("scheduled course-00") for line in run.lines), run.out)
        self.assertEqual(run.state["ghost"], ["course-00"])

    def test_pending_removal_is_reported_and_not_repeated(self):
        run = self.remove(accounts_world(users=[course_user(state="blocked")], ghost=["course-00"]))
        self.assertEqual(run.code, 0, run.out)
        self.assertIn("pending course-00: removal already scheduled", run.lines)
        self.assertEqual(run.events("destroy"), [])

    def test_missing_account_is_reported(self):
        run = self.remove(accounts_world())
        self.assertEqual(run.code, 0, run.out)
        self.assertIn("none course-00 does not exist", run.lines)

    def test_lookup_is_case_insensitive(self):
        run = self.remove(accounts_world(users=[course_user(username="Course-00")]))
        self.assertEqual(run.code, 0, run.out)
        self.assertEqual(run.state["ghost"], ["Course-00"])

    def test_guard_refuses_and_touches_nothing(self):
        cases = {
            "e-mail differs": {"email": "someone.else@example.invalid"},
            "not external": {"external": False},
            "administrator": {"admin": True},
            "bot": {"bot": True},
        }
        script = render(self.dir, "remove-accounts")
        for label, overrides in cases.items():
            with self.subTest(label):
                run = self.run_script(script, accounts_world(users=[course_user(**overrides)], members=MEMBERS_00))
                self.assertEqual(run.code, 1, run.out)
                self.assertTrue(any("course-00 is not a course account" in line and "not touched" in line
                                    for line in run.fails()), run.out)
                self.assertEqual(run.events("destroy") + run.events("block"), [])
                self.assertEqual(run.user("course-00")["state"], "active")
                self.assertEqual(len(run.memberships("course-00")), 2)
                self.assertEqual(run.state["ghost"], [])

    def test_service_errors_are_failures(self):
        world = accounts_world(users=[course_user()], faults={"destroy_solo_owned_groups": ["course-00"]})
        run = self.remove(world)
        self.assertEqual(run.code, 1)
        self.assertTrue(any("transfer ownership" in line for line in run.fails()), run.out)
        self.assertNotIn("scheduled course-00", run.lines)

    def test_refused_removal_blocks_the_account(self):
        for fault in ("destroy_solo_owned_groups", "destroy_denied"):
            with self.subTest(fault):
                world = accounts_world(users=[course_user()], members=MEMBERS_00, faults={fault: ["course-00"]})
                run = self.remove(world)
                self.assertEqual(run.code, 1)
                self.assertTrue(any(line.startswith("FAIL course-00") and line.endswith("account blocked")
                                    for line in run.fails()), run.out)
                self.assertEqual(run.user("course-00")["state"], "blocked")
                self.assertEqual(run.state["ghost"], [])

    def test_failed_block_after_refused_removal_is_reported(self):
        world = accounts_world(users=[course_user()],
                               faults={"destroy_solo_owned_groups": ["course-00"], "block_fails": ["course-00"]})
        run = self.remove(world)
        self.assertEqual(run.code, 1)
        self.assertTrue(any("account could NOT be blocked" in line for line in run.fails()), run.out)
        self.assertEqual(run.user("course-00")["state"], "active")

    def test_unconfirmed_removal_is_a_failure(self):
        for fault in ("destroy_no_migration", "destroy_keeps_members", "destroy_skips_block"):
            with self.subTest(fault):
                world = accounts_world(users=[course_user()], members=MEMBERS_00, faults={fault: ["course-00"]})
                run = self.remove(world)
                self.assertEqual(run.code, 1, run.out)
                self.assertTrue(any(line.startswith("FAIL course-00") for line in run.fails()), run.out)
                self.assertFalse(any(line.startswith("scheduled course-00") for line in run.lines), run.out)

    def test_exception_is_a_failure_and_others_continue(self):
        world = accounts_world(users=[course_user(), course_user("01")], faults={"destroy_denied": ["course-00"]})
        run = self.remove(world, (P00, P01))
        self.assertEqual(run.code, 1)
        self.assertTrue(any("AccessDeniedError" in line for line in run.fails()), run.out)
        self.assertIn("scheduled course-01", run.lines)

    def test_error_during_checks_refuses(self):
        for fault in ("ghost_exists_raises", "email_raises"):
            with self.subTest(fault):
                run = self.remove(accounts_world(users=[course_user()], faults={fault: True}))
                self.assertEqual(run.code, 1)
                self.assertTrue(run.fails(), run.out)
                self.assertEqual(run.events("destroy") + run.events("block"), [])

    def test_no_admin_aborts(self):
        run = self.remove(accounts_world(admin=None, users=[course_user()]))
        self.assertNotEqual(run.code, 0)
        self.assertEqual(run.events("destroy"), [])


if __name__ == "__main__":
    unittest.main()
