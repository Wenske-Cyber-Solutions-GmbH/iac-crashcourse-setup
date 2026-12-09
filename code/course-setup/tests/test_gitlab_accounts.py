"""Behaviour of the rendered course_accounts.rb against the fake GitLab."""
import re
import unittest

from harness import (P00, P01, FakeGitLabCase, accounts_world, course_user, expected_levels, needs_ruby, render,
                     sha256)

PASSWORD_LINE = re.compile(r"^(CREATED|RESET) (course-\d\d) one-time password: (\S+)$")


def passwords(run):
    return {m.group(2): (m.group(1), m.group(3)) for m in map(PASSWORD_LINE.match, run.lines) if m}


@needs_ruby
class NewAccountTests(FakeGitLabCase):
    def test_projects_limit_zero_and_no_admin(self):
        run = self.run_script(render(self.dir, "accounts"), accounts_world())
        self.assertEqual(run.code, 0, run.out)
        created = run.events("user_create")
        self.assertEqual(len(created), 1)
        params = created[0][1]
        self.assertIs(params["external"], True)
        self.assertEqual(params["projects_limit"], 0)
        self.assertIs(params["can_create_group"], False)
        self.assertIs(params["skip_confirmation"], True)
        self.assertNotIn("admin", params)
        user = run.user("course-00")
        self.assertEqual((user["external"], user["projects_limit"], user["can_create_group"], user["admin"]),
                         (True, 0, False, False))
        self.assertTrue(user["password_expires_at"], "password change at first sign-in")

    def test_memberships_are_project_level_only(self):
        run = self.run_script(render(self.dir, "accounts", (P00, P01)), accounts_world())
        self.assertEqual(run.code, 0, run.out)
        for nn in ("00", "01"):
            memberships = run.memberships(f"course-{nn}")
            self.assertEqual({source for kind, source in memberships if kind != "Project"}, set())
            self.assertEqual(run.project_levels(f"course-{nn}"), expected_levels(nn))

    def test_participant_is_maintainer_only_on_own_state(self):
        run = self.run_script(render(self.dir, "accounts", (P00, P01)), accounts_world())
        levels = run.project_levels("course-00")
        self.assertEqual([path for path, level in levels.items() if level >= 40], ["iac-course/state-00"])
        self.assertNotIn("iac-course/state-01", levels)

    def test_password_is_random_printed_last_and_belongs_to_the_account(self):
        run = self.run_script(render(self.dir, "accounts", (P00, P01)), accounts_world())
        issued = passwords(run)
        self.assertEqual(set(issued), {"course-00", "course-01"})
        for username, (state, password) in issued.items():
            self.assertEqual(state, "CREATED")
            self.assertRegex(password, r"^(?=.*[a-z])(?=.*[A-Z])(?=.*[0-9])[A-Za-z0-9]{20}$")
            self.assertEqual(run.user(username)["password_sha256"], sha256(password))
        self.assertNotEqual(issued["course-00"][1], issued["course-01"][1])
        # The run-command output keeps only the last 4 KB: passwords come after everything else.
        readback = run.lines.index("--- read back (no passwords)")
        first_password = min(i for i, line in enumerate(run.lines) if PASSWORD_LINE.match(line))
        self.assertGreater(first_password, readback)
        self.assertTrue(all(PASSWORD_LINE.match(line) or line.startswith("KEPT ") for line in run.lines[first_password:]),
                        run.lines[first_password:])

    def test_passwords_stay_last_when_something_failed(self):
        world = accounts_world(faults={"add_member_unsaved": ["iac-course/labs"]})
        run = self.run_script(render(self.dir, "accounts"), world)
        self.assertEqual(run.code, 1)
        self.assertTrue(PASSWORD_LINE.match(run.lines[-1]), run.lines[-1])
        self.assertTrue(run.fails())
        self.assertLess(run.lines.index(run.fails()[-1]), len(run.lines) - 1)

    def test_no_admin_aborts_without_changes(self):
        run = self.run_script(render(self.dir, "accounts"), accounts_world(admin=None))
        self.assertNotEqual(run.code, 0)
        self.assertEqual(run.events("user_create"), [])
        self.assertNotIn("one-time password", run.out)

    def test_account_is_created_in_the_admins_organization(self):
        # GitLab 19.6 fails with "Namespace organization can't be blank" without organization_id.
        run = self.run_script(render(self.dir, "accounts"), accounts_world())
        self.assertEqual(run.code, 0, run.out)
        self.assertEqual(run.events("user_create")[0][1]["organization_id"], 1)
        self.assertEqual(run.user("course-00")["organization_id"], 1)

    def test_admin_without_organization_falls_back_to_the_first_organization(self):
        run = self.run_script(render(self.dir, "accounts"), accounts_world(admin={"organization_id": None}))
        self.assertEqual(run.code, 0, run.out)
        self.assertEqual(run.events("user_create")[0][1]["organization_id"], 1)

    def test_no_organization_aborts_without_changes(self):
        world = accounts_world(admin={"organization_id": None}, faults={"no_organization": True})
        run = self.run_script(render(self.dir, "accounts"), world)
        self.assertNotEqual(run.code, 0)
        self.assertIn("no organization found", run.err)
        self.assertEqual(run.events("user_create"), [])
        self.assertEqual(run.events("add_member"), [])
        self.assertNotIn("one-time password", run.out)


@needs_ruby
class ExistingAccountTests(FakeGitLabCase):
    """C1, N7, O1: an existing course-<nn> is reused only if it is exactly a course account."""

    def baseline(self, user, members=(), ghost=()):
        return accounts_world(users=[user], members=list(members), ghost=list(ghost))

    def test_course_account_is_kept_and_levels_corrected(self):
        world = self.baseline(course_user(email=P00[2].upper()),
                              [{"user": "course-00", "source": "iac-course/state-00", "level": 50}])
        run = self.run_script(render(self.dir, "accounts"), world)
        self.assertEqual(run.code, 0, run.out)
        self.assertEqual(run.fails(), [])
        self.assertIn("KEPT course-00 password unchanged", run.lines)
        self.assertEqual(passwords(run), {})
        self.assertEqual(run.events("user_create"), [])
        self.assertIsNone(run.user("course-00")["password_sha256"])
        self.assertEqual(run.project_levels("course-00"), expected_levels("00"))

    def test_lookup_is_case_insensitive(self):
        world = self.baseline(course_user(username="Course-00"))
        run = self.run_script(render(self.dir, "accounts"), world)
        self.assertEqual(run.code, 0, run.out)
        self.assertEqual(run.events("user_create"), [])
        self.assertEqual(run.project_levels("Course-00"), expected_levels("00"))
        self.assertIn("KEPT course-00 password unchanged", run.lines)

    def test_case_variant_that_fails_the_check_is_refused(self):
        world = self.baseline(course_user(username="Course-00", email="other@example.invalid"))
        run = self.run_script(render(self.dir, "accounts"), world)
        self.assertEqual(run.code, 1)
        self.assertEqual(run.events("user_create"), [])
        self.assertTrue(any("exists but is not a course account" in line for line in run.fails()), run.out)

    CASES = {
        "e-mail differs": ({"email": "someone.else@example.invalid"}, [], []),
        "not external": ({"external": False}, [], []),
        "administrator": ({"admin": True}, [], []),
        "bot": ({"bot": True}, [], []),
        "projects limit": ({"projects_limit": 5}, [], []),
        "can create groups": ({"can_create_group": True}, [], []),
        "blocked": ({"state": "blocked"}, [], []),
        "deactivated": ({"state": "deactivated"}, [], []),
        "banned": ({"state": "banned"}, [], []),
        "removal pending": ({}, [], ["course-00"]),
        "group member": ({}, [{"user": "course-00", "source_type": "Namespace", "source": "iac-course", "level": 10}], []),
        "group access request": ({}, [{"user": "course-00", "source_type": "Namespace", "source": "other",
                                       "level": 10, "requested": True}], []),
        "other project": ({}, [{"user": "course-00", "source": "other/secret", "level": 40}], []),
        "other participant's state": ({}, [{"user": "course-00", "source": "iac-course/state-01", "level": 40}], []),
    }

    def test_identity_guard_refuses_and_changes_nothing(self):
        script = render(self.dir, "accounts")
        for label, (overrides, members, ghost) in self.CASES.items():
            with self.subTest(label):
                world = self.baseline(course_user(**overrides), members, ghost)
                before = {(m.get("source_type", "Project"), m["source"]): m["level"] for m in world["members"]}
                run = self.run_script(script, world)
                self.assertEqual(run.code, 1, run.out)
                self.assertTrue(any("course-00 exists but is not a course account" in line and "nothing changed" in line
                                    for line in run.fails()), run.out)
                self.assertEqual(run.memberships("course-00"), before)
                self.assertEqual(run.events("user_update") + run.events("add_member") + run.events("member_update")
                                 + run.events("user_create"), [])
                self.assertEqual(passwords(run), {})

    def test_error_during_identity_check_refuses(self):
        world = self.baseline(course_user())
        world["faults"] = {"project_member_where_raises": True}
        run = self.run_script(render(self.dir, "accounts"), world)
        self.assertEqual(run.code, 1)
        self.assertTrue(any("identity check failed" in line for line in run.fails()), run.out)
        self.assertEqual(run.events("add_member") + run.events("user_update"), [])

    def test_unreadable_attribute_refuses(self):
        world = self.baseline(course_user())
        world["faults"] = {"email_raises": True}
        run = self.run_script(render(self.dir, "accounts"), world)
        self.assertEqual(run.code, 1)
        self.assertTrue(any("identity check failed" in line for line in run.fails()), run.out)
        self.assertEqual(run.events("add_member") + run.events("user_update"), [])

    def test_refused_participant_does_not_stop_the_others(self):
        world = self.baseline(course_user(email="someone.else@example.invalid"))
        run = self.run_script(render(self.dir, "accounts", (P00, P01)), world)
        self.assertEqual(run.code, 1)
        self.assertEqual(run.project_levels("course-01"), expected_levels("01"))
        self.assertIn("course-01", passwords(run))
        self.assertEqual(run.project_levels("course-00"), {})


@needs_ruby
class FailureTests(FakeGitLabCase):
    """M5, N6: every failure is counted, read back and ends with exit 1."""

    def test_failed_create_changes_nothing(self):
        run = self.run_script(render(self.dir, "accounts"), accounts_world(faults={"user_create_unsaved": True}))
        self.assertEqual(run.code, 1)
        self.assertTrue(any(line.startswith("FAIL account course-00") for line in run.fails()), run.out)
        self.assertEqual(run.events("add_member"), [])
        self.assertEqual(passwords(run), {})

    def test_membership_that_is_not_saved_is_a_failure(self):
        world = accounts_world(faults={"add_member_unsaved": ["iac-course/labs"]})
        run = self.run_script(render(self.dir, "accounts"), world)
        self.assertEqual(run.code, 1)
        self.assertTrue(any(line.startswith("FAIL course-00: iac-course/labs:") for line in run.fails()), run.out)
        self.assertIn("course-00", passwords(run), "the password of a created account is still shown")

    def test_membership_missing_at_read_back_is_a_failure(self):
        world = accounts_world(faults={"add_member_not_stored": ["iac-course/labs"]})
        run = self.run_script(render(self.dir, "accounts"), world)
        self.assertEqual(run.code, 1)
        problems = [line for line in run.fails() if line.startswith("FAIL course-00: PROBLEMS")]
        self.assertEqual(len(problems), 1, run.out)
        self.assertIn("iac-course/labs level nil, expected 20", problems[0])

    def test_settings_that_did_not_stick_are_a_failure(self):
        world = accounts_world(faults={"sticky_user": {"projects_limit": 10}})
        run = self.run_script(render(self.dir, "accounts"), world)
        self.assertEqual(run.code, 1)
        self.assertTrue(any(line.startswith("FAIL course-00: PROBLEMS") and "projects_limit" in line
                            for line in run.fails()), run.out)

    def test_level_that_does_not_stick_is_a_failure(self):
        world = accounts_world(users=[course_user()],
                               members=[{"user": "course-00", "source": "iac-course/state-00", "level": 50}],
                               faults={"member_update_ignores": ["course-00"]})
        run = self.run_script(render(self.dir, "accounts"), world)
        self.assertEqual(run.code, 1)
        problems = [line for line in run.fails() if line.startswith("FAIL course-00: PROBLEMS")]
        self.assertEqual(len(problems), 1, run.out)
        self.assertIn("iac-course/state-00 level 50, expected 40", problems[0])

    def test_failed_update_after_create_shows_password_and_fails(self):
        world = accounts_world(faults={"user_update_raises": ["course-00"]})
        run = self.run_script(render(self.dir, "accounts"), world)
        self.assertEqual(run.code, 1)
        self.assertEqual(passwords(run)["course-00"][0], "CREATED", "the account exists, so its password is shown")
        self.assertTrue(any(line.startswith("FAIL account course-00: RuntimeError: update failed")
                            for line in run.fails()), run.out)
        self.assertEqual(run.events("add_member"), [])

    def test_password_change_not_forced_is_a_failure(self):
        for sub in ("created", "reset"):
            (self.dir / sub).mkdir()
        cases = {
            "created": (render(self.dir / "created", "accounts"), accounts_world()),
            "reset": (render(self.dir / "reset", "accounts", (P00,), "--only", "00", "--reset"),
                      accounts_world(users=[course_user()])),
        }
        for label, (script, world) in cases.items():
            with self.subTest(label):
                world["faults"] = {"user_update_ignores": ["password_expires_at"]}
                run = self.run_script(script, world)
                self.assertEqual(run.code, 1, run.out)
                self.assertTrue(any(line.startswith("FAIL course-00: PROBLEMS")
                                    and "password change at next sign-in not forced" in line
                                    for line in run.fails()), run.out)
                self.assertIn("course-00", passwords(run))

    def test_account_missing_at_read_back_is_a_failure(self):
        run = self.run_script(render(self.dir, "accounts"), accounts_world(faults={"user_create_not_stored": True}))
        self.assertEqual(run.code, 1)
        self.assertIn("FAIL course-00: missing", run.lines)

    def test_missing_project_is_a_failure(self):
        world = accounts_world()
        world["projects"] = [p for p in world["projects"] if p["path"] != "iac-template/opentofu-pipeline"]
        run = self.run_script(render(self.dir, "accounts"), world)
        self.assertEqual(run.code, 1)
        self.assertTrue(any("iac-template/opentofu-pipeline: RuntimeError: project not found" in line
                            for line in run.fails()), run.out)

    def test_failure_count_and_exit_code(self):
        run = self.run_script(render(self.dir, "accounts"),
                              accounts_world(users=[course_user(email="someone.else@example.invalid")]))
        self.assertEqual(run.code, 1)
        self.assertNotIn("failures=0", run.lines)


@needs_ruby
class ResetTests(FakeGitLabCase):
    def reset_script(self):
        return render(self.dir, "accounts", (P00,), "--only", "00", "--reset")

    def test_reset_issues_new_password_for_course_account(self):
        run = self.run_script(self.reset_script(), accounts_world(users=[course_user()]))
        self.assertEqual(run.code, 0, run.out)
        state, password = passwords(run)["course-00"]
        self.assertEqual(state, "RESET")
        self.assertEqual(run.user("course-00")["password_sha256"], sha256(password))
        self.assertTrue(run.user("course-00")["password_expires_at"])
        self.assertEqual(run.events("user_create"), [])

    def test_reset_needs_existing_account(self):
        run = self.run_script(self.reset_script(), accounts_world())
        self.assertEqual(run.code, 1)
        self.assertEqual(run.events("user_create"), [])
        self.assertEqual(passwords(run), {})

    def test_reset_refuses_account_that_fails_the_identity_check(self):
        run = self.run_script(self.reset_script(),
                              accounts_world(users=[course_user(email="someone.else@example.invalid")]))
        self.assertEqual(run.code, 1)
        self.assertIsNone(run.user("course-00")["password_sha256"])
        self.assertEqual(passwords(run), {})

    def test_failed_reset_shows_no_password_and_changes_no_membership(self):
        world = accounts_world(users=[course_user()], faults={"user_update_raises": ["course-00"]})
        run = self.run_script(self.reset_script(), world)
        self.assertEqual(run.code, 1)
        self.assertEqual(passwords(run), {})
        self.assertEqual(run.events("add_member"), [])


@needs_ruby
class ExpiryTests(FakeGitLabCase):
    """P1-M5: --expires sets expires_at on every course membership as a safety net; read back."""

    DATE = "2099-01-02"

    def expiries(self, run, username):
        return {m["source"]: m["expires_at"] for m in run.state["members"] if m["user"] == username}

    def test_expiry_is_set_on_every_new_membership(self):
        run = self.run_script(render(self.dir, "accounts", (P00,), "--expires", self.DATE), accounts_world())
        self.assertEqual(run.code, 0, run.out)
        self.assertEqual(self.expiries(run, "course-00"), {path: self.DATE for path in expected_levels("00")})
        self.assertTrue(any(line.startswith("course-00: ok") and f"expires={self.DATE}" in line for line in run.lines),
                        run.out)

    def test_existing_memberships_get_the_expiry(self):
        members = [{"user": "course-00", "source": "iac-course/labs", "level": 20},
                   {"user": "course-00", "source": "iac-course/state-00", "level": 50, "expires_at": "2099-09-09"}]
        world = accounts_world(users=[course_user()], members=members)
        run = self.run_script(render(self.dir, "accounts", (P00,), "--expires", self.DATE), world)
        self.assertEqual(run.code, 0, run.out)
        self.assertEqual(self.expiries(run, "course-00"), {path: self.DATE for path in expected_levels("00")})
        self.assertEqual(run.project_levels("course-00"), expected_levels("00"))

    def test_expiry_that_does_not_stick_is_a_failure(self):
        for fault in ("add_member_ignores_expiry", "member_update_ignores_expiry"):
            with self.subTest(fault):
                members = [] if fault.startswith("add") else [
                    {"user": "course-00", "source": path, "level": level} for path, level in expected_levels("00").items()]
                users = [] if fault.startswith("add") else [course_user()]
                world = accounts_world(users=users, members=members, faults={fault: True})
                run = self.run_script(render(self.dir, "accounts", (P00,), "--expires", self.DATE), world)
                self.assertEqual(run.code, 1, run.out)
                problems = [line for line in run.fails() if line.startswith("FAIL course-00: PROBLEMS")]
                self.assertEqual(len(problems), 1, run.out)
                self.assertIn(f"iac-course/labs expires nil, expected {self.DATE}", problems[0])

    def test_without_expires_no_expiry_is_touched(self):
        members = [{"user": "course-00", "source": "iac-course/labs", "level": 20, "expires_at": "2099-09-09"}]
        world = accounts_world(users=[course_user()], members=members)
        run = self.run_script(render(self.dir, "accounts"), world)
        self.assertEqual(run.code, 0, run.out)
        expiries = self.expiries(run, "course-00")
        self.assertEqual(expiries.pop("iac-course/labs"), "2099-09-09")
        self.assertEqual(set(expiries.values()), {None})


if __name__ == "__main__":
    unittest.main()
