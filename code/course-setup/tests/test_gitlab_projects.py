"""Behaviour of the rendered course_projects.rb against the fake GitLab."""
import unittest

from harness import P00, P01, FakeGitLabCase, course_user, needs_ruby, render

LAB5 = "iac-course/azure-infra-course"
PROJECTS = ("iac-course/labs", "iac-course/azure-infra-course", "iac-course/state-00", "iac-course/state-01",
            "iac-course-internal/course-internal", "iac-course-internal/course-slides")


def world(**extra):
    base = {"groups": [], "projects": [], "users": [], "members": []}
    base.update(extra)
    return base


TEMPLATE = "iac-template/azure-infra"


def infra_runners():
    """The plan and apply runners of the infra code, enabled for the template project only."""
    return [{"id": 4, "description": "plan", "tags": ["protected-branch-false"], "project_paths": [TEMPLATE]},
            {"id": 5, "description": "apply", "tags": ["protected-branch-true"], "access_level": "ref_protected",
             "project_paths": [TEMPLATE]}]


def existing():
    """Both groups and all projects exist, private, with request access on; the infra runners exist."""
    return world(groups=[{"path": "iac-course"}, {"path": "iac-course-internal"}, {"path": "iac-template"}],
                 projects=[{"path": path} for path in PROJECTS] + [{"path": TEMPLATE}],
                 runners=infra_runners())


@needs_ruby
class ProjectsTests(FakeGitLabCase):
    def run_projects(self, scenario, *extra):
        return self.run_script(render(self.dir, "projects", (P00, P01), *extra), scenario)

    def test_fresh_instance_gets_private_groups_and_projects(self):
        run = self.run_projects(world())
        self.assertEqual(run.code, 0, run.out)
        for path in ("iac-course", "iac-course-internal"):
            group = run.group(path)
            self.assertEqual((group["visibility_level"], group["request_access_enabled"], group["organization_id"]),
                             (0, False, 1))
        self.assertEqual(sorted(p["path"] for p in run.state["projects"]), sorted(PROJECTS))
        for project in run.state["projects"]:
            self.assertEqual(project["visibility_level"], 0)
            self.assertIs(project["request_access_enabled"], False)
            self.assertIs(project["shared_runners_enabled"], False)
            self.assertIs(project["group_runners_enabled"], False)
            self.assertIs(project["keep_latest_artifact"], False)
            self.assertEqual(project["pipeline_variables_minimum_override_role"], "no_one_allowed")
            self.assertIs(project["only_allow_merge_if_pipeline_succeeds"], True)
            self.assertIs(project["only_allow_merge_if_all_discussions_are_resolved"], True)
            self.assertEqual(project["protected"], [])
            self.assertEqual(project["auto_cancel_pending_pipelines"], "disabled")
            self.assertIs(project["protect_merge_request_pipelines"], False)
        self.assertEqual(run.events("add_member") + run.events("member_update"), [])
        for path in ("iac-course", "iac-course-internal"):
            self.assertEqual(run.group(path)["shared_runners_setting"], "disabled_and_unoverridable", path)

    def test_existing_groups_get_instance_runners_disabled_and_unoverridable(self):
        """P1-I3: a Maintainer of state-<nn> must not be able to switch instance runners back on."""
        scenario = existing()
        scenario["groups"][0].update(shared_runners_enabled=False, allow_descendants_override_disabled_shared_runners=True)
        run = self.run_projects(scenario)
        self.assertEqual(run.code, 0, run.out)
        for path in ("iac-course", "iac-course-internal"):
            self.assertEqual(run.group(path)["shared_runners_setting"], "disabled_and_unoverridable", path)
        calls = run.events("shared_runners_service")
        self.assertEqual(sorted(call[1] for call in calls), ["iac-course", "iac-course-internal"])
        self.assertTrue(all(call[2] == "disabled_and_unoverridable" for call in calls), calls)
        self.assertTrue(any("instance_runners=disabled_and_unoverridable" in line for line in run.lines), run.out)

    def test_refused_group_runner_setting_is_a_failure(self):
        scenario = existing()
        scenario["faults"] = {"shared_runners_service_error": ["iac-course"]}
        run = self.run_projects(scenario)
        self.assertEqual(run.code, 1)
        self.assertTrue(any(line.startswith("FAIL group iac-course instance runners") for line in run.fails()), run.out)
        self.assertIn("FAIL group iac-course: instance runners enabled, expected disabled_and_unoverridable", run.lines)

    def test_group_runner_setting_that_does_not_stick_is_a_failure(self):
        for setting in ("enabled", "disabled_and_overridable"):
            with self.subTest(setting):
                scenario = existing()
                scenario["faults"] = {"shared_runners_service_ignores": ["iac-course-internal"]}
                if setting == "disabled_and_overridable":
                    scenario["groups"][1].update(shared_runners_enabled=False,
                                                 allow_descendants_override_disabled_shared_runners=True)
                run = self.run_projects(scenario)
                self.assertEqual(run.code, 1)
                self.assertIn(f"FAIL group iac-course-internal: instance runners {setting}, "
                              "expected disabled_and_unoverridable", run.lines)

    def test_existing_non_private_group_aborts(self):
        for level in (10, 20):
            with self.subTest(level):
                scenario = existing()
                scenario["groups"][0]["visibility_level"] = level
                scenario["projects"][0]["visibility_level"] = 20
                run = self.run_projects(scenario)
                self.assertNotEqual(run.code, 0)
                self.assertIn("is not private", run.err)
                self.assertEqual(run.events("project_create") + run.events("project_update"), [])
                self.assertEqual(run.group("iac-course")["visibility_level"], level)

    def test_existing_subgroup_aborts(self):
        scenario = existing()
        scenario["groups"][0]["parent_id"] = 7
        run = self.run_projects(scenario)
        self.assertNotEqual(run.code, 0)
        self.assertEqual(run.events("project_update"), [])

    def test_existing_group_request_access_is_disabled(self):
        run = self.run_projects(existing())
        self.assertEqual(run.code, 0, run.out)
        self.assertIs(run.group("iac-course")["request_access_enabled"], False)
        self.assertIs(run.group("iac-course-internal")["request_access_enabled"], False)

    def test_group_that_is_not_created_aborts(self):
        run = self.run_projects(world(faults={"group_create_unsaved": ["iac-course"]}))
        self.assertNotEqual(run.code, 0)
        self.assertEqual(run.events("project_create"), [])

    def test_no_organization_aborts(self):
        run = self.run_projects(world(admin={"organization_id": None}, faults={"no_organization": True}))
        self.assertNotEqual(run.code, 0)
        self.assertEqual(run.events("group_create"), [])

    def test_no_admin_aborts(self):
        run = self.run_projects(world(admin=None))
        self.assertNotEqual(run.code, 0)
        self.assertEqual(run.events("group_create"), [])

    def test_project_in_wrong_namespace_is_a_failure(self):
        run = self.run_projects(world(faults={"project_create_personal": ["labs"]}))
        self.assertEqual(run.code, 1)
        self.assertTrue(any("project is in root, expected iac-course" in line for line in run.fails()), run.out)
        self.assertEqual([e for e in run.events("project_update") if e[1] == "root/labs"], [])

    def test_project_that_is_not_created_is_a_failure(self):
        run = self.run_projects(world(faults={"project_create_unsaved": ["labs"]}))
        self.assertEqual(run.code, 1)
        self.assertTrue(any(line.startswith("FAIL project iac-course/labs") for line in run.fails()), run.out)
        self.assertIsNotNone(run.project("iac-course/state-00"))

    def test_project_missing_at_read_back_is_a_failure(self):
        run = self.run_projects(world(faults={"project_create_not_stored": ["labs"]}))
        self.assertEqual(run.code, 1)
        self.assertIn("FAIL iac-course/labs: missing", run.lines)

    def test_existing_project_gets_auto_cancel_disabled(self):
        scenario = existing()
        run = self.run_projects(scenario)
        self.assertEqual(run.code, 0, run.out)
        self.assertEqual({p["path"]: p["auto_cancel_pending_pipelines"] for p in run.state["projects"] if p["path"] != TEMPLATE},
                         {path: "disabled" for path in PROJECTS})
        self.assertTrue(any("auto_cancel=disabled" in line for line in run.lines), run.out)

    def test_auto_cancel_that_does_not_stick_is_a_failure(self):
        scenario = existing()
        scenario["faults"] = {"project_update_ignores": ["auto_cancel_pending_pipelines"]}
        run = self.run_projects(scenario)
        self.assertEqual(run.code, 1)
        self.assertIn("FAIL iac-course/azure-infra-course: auto-cancel redundant pipelines is enabled, expected disabled",
                      run.lines)

    def test_existing_project_gets_mr_pipeline_access_to_protected_resources_off(self):
        """GitLab 19.6 enables it by default; the trainer rules say keep it off."""
        run = self.run_projects(existing())
        self.assertEqual(run.code, 0, run.out)
        self.assertEqual({p["path"]: p["protect_merge_request_pipelines"] for p in run.state["projects"] if p["path"] != TEMPLATE},
                         {path: False for path in PROJECTS})
        self.assertTrue(any(line.startswith(f"{LAB5}:") and "mr_protected_access=false" in line
                            for line in run.lines), run.out)

    def test_mr_pipeline_access_that_does_not_stick_is_a_failure(self):
        scenario = existing()
        scenario["faults"] = {"project_update_ignores": ["protect_merge_request_pipelines"]}
        run = self.run_projects(scenario)
        self.assertEqual(run.code, 1)
        self.assertIn(f"FAIL {LAB5}: merge request pipelines can access protected variables and runners "
                      "(protect_merge_request_pipelines=true), expected false", run.lines)

    def test_existing_public_project_is_made_private(self):
        scenario = existing()
        scenario["projects"][0].update(visibility_level=20)
        run = self.run_projects(scenario)
        self.assertEqual(run.code, 0, run.out)
        self.assertEqual(run.project("iac-course/labs")["visibility_level"], 0)

    def test_visibility_that_does_not_stick_is_a_failure(self):
        scenario = existing()
        scenario["projects"][0].update(visibility_level=20)
        scenario["faults"] = {"project_update_ignores": ["visibility_level"]}
        run = self.run_projects(scenario)
        self.assertEqual(run.code, 1)
        self.assertTrue(any("project is not private" in line for line in run.fails()), run.out)

    def test_course_account_as_group_member_is_a_failure(self):
        for username in ("course-00", "Course-01"):
            with self.subTest(username):
                scenario = existing()
                scenario["users"] = [course_user(username=username)]
                scenario["members"] = [{"user": username, "source_type": "Namespace", "source": "iac-course",
                                        "level": 10}]
                run = self.run_projects(scenario)
                self.assertEqual(run.code, 1, run.out)
                self.assertTrue(any("has course accounts as members" in line for line in run.fails()), run.out)

    def test_protect_main_replaces_the_rule(self):
        scenario = existing()
        scenario["protected"] = [{"project": LAB5, "name": "main", "push": [30], "merge": [30]}]
        run = self.run_projects(scenario, "--protect-main")
        self.assertEqual(run.code, 0, run.out)
        self.assertEqual(run.project(LAB5)["protected"], [{"name": "main", "push": [0], "merge": [40]}])

    def test_protect_main_touches_only_the_lab5_project(self):
        """Labs, state-<nn>, course-internal and course-slides stay pushable before the first push."""
        scenario = existing()
        scenario["protected"] = [{"project": "iac-course/state-00", "name": "main", "push": [30], "merge": [30]}]
        run = self.run_projects(scenario, "--protect-main")
        self.assertEqual(run.code, 0, run.out)
        for path in PROJECTS:
            if path == LAB5:
                continue
            expected = [{"name": "main", "push": [30], "merge": [30]}] if path == "iac-course/state-00" else []
            self.assertEqual(run.project(path)["protected"], expected, path)
        touched = {event[1] for event in run.events("branch_destroy") + run.events("branch_create")}
        self.assertEqual(touched, {LAB5})

    def test_failed_protection_keeps_the_old_rule(self):
        scenario = existing()
        scenario["protected"] = [{"project": LAB5, "name": "main", "push": [0], "merge": [40]}]
        scenario["faults"] = {"protect_unsaved": [LAB5]}
        run = self.run_projects(scenario, "--protect-main")
        self.assertEqual(run.code, 1)
        self.assertEqual(run.project(LAB5)["protected"], [{"name": "main", "push": [0], "merge": [40]}])
        self.assertTrue(any(line.startswith(f"FAIL project {LAB5}") for line in run.fails()), run.out)

    def test_missing_rule_at_read_back_is_a_failure(self):
        scenario = existing()
        scenario["faults"] = {"protect_not_stored": [LAB5]}
        run = self.run_projects(scenario, "--protect-main")
        self.assertEqual(run.code, 1)
        self.assertIn(f"FAIL {LAB5}: main is not protected", run.lines)

    def test_without_protect_main_no_rule_is_touched(self):
        scenario = existing()
        scenario["protected"] = [{"project": "iac-course/state-00", "name": "main", "push": [30], "merge": [30]}]
        run = self.run_projects(scenario)
        self.assertEqual(run.code, 0, run.out)
        self.assertEqual(run.events("branch_destroy") + run.events("branch_create"), [])


    def assigned(self, run):
        return sorted(event[1] for event in run.events("assign_runner") if event[2] == LAB5)

    def test_protect_main_enables_both_infra_runners_once(self):
        scenario = existing()
        run = self.run_projects(scenario, "--protect-main")
        self.assertEqual(run.code, 0, run.out)
        self.assertEqual(self.assigned(run), ["apply", "plan"])
        scenario["runners"] = [dict(r, project_paths=[TEMPLATE, LAB5]) for r in infra_runners()]
        again = self.run_projects(scenario, "--protect-main")
        self.assertEqual(again.code, 0, again.out)
        self.assertEqual(self.assigned(again), [])

    def test_without_protect_main_no_runner_is_enabled(self):
        run = self.run_projects(existing())
        self.assertEqual(run.code, 0, run.out)
        self.assertEqual(self.assigned(run), [])

    def test_runner_with_wrong_settings_is_refused(self):
        cases = {
            "apply not protected": (1, {"access_level": "not_protected"}, "access not_protected, expected ref_protected"),
            "apply with plan tag": (1, {"tags": ["protected-branch-false"]}, "expected [\"protected-branch-true\"]"),
            "plan runs untagged": (0, {"run_untagged": True}, "runs untagged jobs"),
        }
        for label, (index, change, message) in cases.items():
            with self.subTest(label):
                scenario = existing()
                scenario["runners"][index].update(change)
                run = self.run_projects(scenario, "--protect-main")
                self.assertEqual(run.code, 1, run.out)
                name = scenario["runners"][index]["description"]
                self.assertNotIn(name, self.assigned(run))
                self.assertTrue(any(message in line for line in run.fails()), run.out)

    def test_missing_or_duplicate_runner_is_a_failure(self):
        for label, runners in {"missing": infra_runners()[1:],
                               "duplicate": infra_runners() + [dict(infra_runners()[0], id=9)]}.items():
            with self.subTest(label):
                scenario = existing()
                scenario["runners"] = runners
                run = self.run_projects(scenario, "--protect-main")
                self.assertEqual(run.code, 1, run.out)
                self.assertNotIn("plan", self.assigned(run))
                self.assertTrue(any("project runners named plan" in line for line in run.fails()), run.out)

    def test_refused_assignment_is_a_failure(self):
        scenario = existing()
        scenario["faults"] = {"assign_runner_fails": ["apply"]}
        run = self.run_projects(scenario, "--protect-main")
        self.assertEqual(run.code, 1, run.out)
        self.assertTrue(any("runner apply enabled" in line and "cannot assign" in line for line in run.fails()), run.out)


if __name__ == "__main__":
    unittest.main()
