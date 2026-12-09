import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

from render import MAIN_IF, MR_IF, all_lines, load_spec, render, script

ROOT = Path(__file__).resolve().parent.parent
NAME = "validate-plan-apply"
TEMPLATE = ROOT / "templates" / f"{NAME}.yml"
R = "terraform"
CHANGES = [f"{R}/**/*", "modules/**/*", ".gitlab-ci.yml", ".tflint.hcl", ".checkov.yaml"]
TOFU_SHA = "c1f0d6b34d8328f963d3b1ad10896fae30a6c6890596190ffef477dab991090f"
TERRAFORM_SHA = "e6f16b2f0b137ee5729caa8c4e79a3bae4ee261acd198a1fcfa8584a6296605b"
ALLOWED_JOB_VARIABLES = {"TF_IN_AUTOMATION", "TF_INPUT", "CHECKPOINT_DISABLE"}

# GitLab's rule for grouping jobs in the pipeline graph (PARALLEL_VARIANT_REGEX).
GITLAB_PARALLEL_SUFFIX = re.compile(r"([\b\s:]+((\[.*\])|(\d+[\s:/\\]+\d+))){1,3}\s*\Z")
# GitLab's rule for resource group keys: no slash at either end, at most 255 characters.
_ENV_CHARS = r"a-zA-Z0-9_/${}. \-"
_ENV_CHARS_NO_SLASH = r"a-zA-Z0-9_${}. \-"
GITLAB_RESOURCE_GROUP_KEY = re.compile(rf"\A[{_ENV_CHARS_NO_SLASH}]([{_ENV_CHARS}]*[{_ENV_CHARS_NO_SLASH}])?\Z")
GITLAB_MAX_NAME = 255  # job names (Processable entry) and resource group keys
LONGEST_ROOT = "x" * 63  # the longest tf_root the input regex allows
COURSE_ROOTS = [f"terraform-{n:02d}" for n in range(13)]  # terraform-00 ... terraform-12

# The consumer's .gitlab-ci.yml (README example): workflow and stages live there.
CONSUMER = {
    "workflow": {"rules": [{"when": "always"}]},
    "stages": ["validate", "plan", "review", "apply", "cleanup"],
}

MR_JOBS = {f"{a}_{R}" for a in ("fmt", "validate", "tflint", "checkov", "plan", "show", "checkov_plan")}
MAIN_JOBS = {f"{a}_{R}" for a in ("fmt", "validate", "plan", "force_release_lock", "show", "checkov_plan", "apply")}
FIXED = {f"apply_{R}", f"force_release_lock_{R}"}  # always the apply runner
ROUTED = (MR_JOBS | MAIN_JOBS) - FIXED  # tag from CI_COMMIT_REF_PROTECTED
ROUTED_TAG = ["protected-branch-$CI_COMMIT_REF_PROTECTED"]
APPLY_TAG = ["protected-branch-true"]
RUNNER_TAGS = {"protected-branch-false", "protected-branch-true"}  # the tags the two runners carry


def tofu(**inputs):
    return render(NAME, **{"tf_root": R, "tf_implementation": "tofu", "tf_version": "1.13.10", **inputs})


def terraform(**inputs):
    return render(NAME, **{"tf_root": R, "tf_implementation": "terraform", "tf_version": "1.17.2", **inputs})


def condition_holds(condition, ctx):
    """The two rule conditions the component uses, evaluated like GitLab does."""
    if condition == MR_IF:
        return ctx.get("CI_PIPELINE_SOURCE") == "merge_request_event"
    if condition == MAIN_IF:
        branch = ctx.get("CI_COMMIT_BRANCH")
        return branch is not None and branch == ctx["CI_DEFAULT_BRANCH"]
    raise AssertionError(f"unexpected rule condition: {condition}")


def first_rule(job, ctx, changed=None):
    """First matching rule like GitLab, or None; changed=None means changes always match."""
    for rule in job["rules"]:
        if not condition_holds(rule["if"], ctx):
            continue
        if "changes" in rule and changed is not None:
            patterns = [p.replace("**/*", "") for p in rule["changes"]]
            if not any(f == p or (p.endswith("/") and f.startswith(p)) for f in changed for p in patterns):
                continue
        return None if rule.get("when") == "never" else rule
    return None


def expand_existing(value, variables):
    """Like GitLab: known variables are replaced, unknown ones stay literal."""
    return re.sub(r"\$\{(\w+)\}|\$(\w+)",
                  lambda m: variables.get(m.group(1) or m.group(2), m.group(0)), value)


def pipeline(doc, ctx, changed=None):
    """{job: tags} of the jobs GitLab would create; tags expand from ctx and job variables only."""
    result = {}
    for name, job in doc.items():
        rule = first_rule(job, ctx, changed)
        if rule is None:
            continue
        variables = {**ctx, **job.get("variables", {})}
        result[name] = [expand_existing(tag, variables) for tag in job["tags"]]
    return result


MR = {"CI_PIPELINE_SOURCE": "merge_request_event", "CI_DEFAULT_BRANCH": "main",
      "CI_COMMIT_REF_PROTECTED": "false"}
MAIN_PUSH = {"CI_PIPELINE_SOURCE": "push", "CI_COMMIT_BRANCH": "main", "CI_DEFAULT_BRANCH": "main",
             "CI_COMMIT_REF_PROTECTED": "true"}


def run_sh(text, env=None, cwd=None):
    return subprocess.run(["sh", "-c", text], capture_output=True, text=True, env=env, cwd=cwd)


def state_address_lines(job):
    """The two export lines that point the http backend at the state."""
    return [line for line in all_lines(job) if line.startswith("export TF_HTTP_")]


def install_block(jobs, root=R):
    return next(line for line in jobs[f"fmt_{root}"]["before_script"] if line.startswith("case "))


class Spec(unittest.TestCase):
    def test_inputs_and_defaults(self):
        spec = load_spec(NAME)
        self.assertEqual(set(spec), {"tf_root", "tf_implementation", "tf_version", "use_terragrunt",
                                     "apply_when", "image", "tflint_version", "tflint_sha256", "checkov_image"})
        for required in ("tf_root", "tf_implementation", "tf_version"):
            self.assertNotIn("default", spec[required], required)
        self.assertEqual(spec["tf_implementation"]["options"], ["terraform", "tofu"])
        self.assertEqual(spec["tf_version"]["options"], ["1.13.10", "1.17.2"])
        self.assertEqual(spec["use_terragrunt"]["type"], "boolean")
        self.assertIs(spec["use_terragrunt"]["default"], False)
        self.assertEqual(spec["apply_when"]["options"], ["manual", "on_success"])
        self.assertEqual(spec["apply_when"]["default"], "manual")

    def test_images_are_pinned_by_digest(self):
        spec = load_spec(NAME)
        for key in ("image", "checkov_image"):
            self.assertRegex(spec[key]["default"], r"@sha256:[0-9a-f]{64}$", key)
        self.assertTrue(spec["image"]["default"].startswith("alpine:3.22@"))
        self.assertRegex(spec["checkov_image"]["default"], r"^[a-z0-9./-]*checkov:\d+\.\d+\.\d+@sha256:")
        self.assertRegex(spec["tflint_sha256"]["default"], r"^[0-9a-f]{64}$")

    def test_required_inputs(self):
        for missing in ("tf_root", "tf_implementation", "tf_version"):
            inputs = {"tf_root": R, "tf_implementation": "tofu", "tf_version": "1.13.10"}
            del inputs[missing]
            with self.assertRaises(KeyError, msg=missing):
                render(NAME, **inputs)

    def test_invalid_inputs_are_rejected(self):
        with self.assertRaises(ValueError):
            tofu(tf_implementation="terragrunt")
        with self.assertRaises(ValueError):
            tofu(tf_version="1.0.0")
        with self.assertRaises(ValueError):
            tofu(apply_when="always")
        with self.assertRaises(TypeError):
            tofu(use_terragrunt="false")
        for removed in ("state_name", "plan_tag", "apply_tag"):
            with self.assertRaises(KeyError, msg=removed):
                tofu(**{removed: "x"})

    def test_tf_root_is_one_folder_name(self):
        for bad in ("", ".", "..", "/abs", "a/b", "terraform/", "../x", "a b", "it's", 'a"b', "a$b", "a;b",
                    "a:b", "a.b", "Terraform", "-lead", "_lead", "a [b]", "x" * 64):
            with self.assertRaises(ValueError, msg=bad):
                tofu(tf_root=bad)
        for good in ("terraform", *COURSE_ROOTS, "example", "0", "a_b-1", LONGEST_ROOT):
            tofu(tf_root=good)


class Structure(unittest.TestCase):
    def setUp(self):
        self.jobs = tofu()

    def test_job_names(self):
        self.assertEqual(set(self.jobs), MR_JOBS | MAIN_JOBS)
        self.assertEqual(len(self.jobs), 9)

    def test_no_workflow_stages_or_globals_in_the_component(self):
        # workflow and stages live in the consumer; globals would collide between root modules.
        for forbidden in ("workflow", "stages", "variables", "default", "include"):
            self.assertNotIn(forbidden, self.jobs)
        for name, job in self.jobs.items():
            self.assertIsInstance(job, dict, name)
            self.assertFalse(name.startswith("."), name)

    def test_every_stage_exists_in_the_consumer(self):
        stages = {n: j["stage"] for n, j in self.jobs.items()}
        self.assertLessEqual(set(stages.values()), set(CONSUMER["stages"]))
        expected = {"fmt": "validate", "validate": "validate", "tflint": "validate", "checkov": "validate",
                    "plan": "plan", "force_release_lock": "plan", "show": "review", "checkov_plan": "review",
                    "apply": "apply"}
        self.assertEqual(stages, {f"{a}_{R}": s for a, s in expected.items()})

    def test_consumer_merge_keeps_consumer_workflow_and_stages(self):
        # The project's own keys win over the include.
        merged = {**self.jobs, **CONSUMER}
        self.assertEqual(merged["workflow"], CONSUMER["workflow"])
        self.assertEqual(merged["stages"], CONSUMER["stages"])
        self.assertFalse(set(self.jobs) & set(CONSUMER))

    def test_two_root_modules_do_not_collide(self):
        a = render(NAME, tf_root="terraform-01", tf_implementation="tofu", tf_version="1.13.10")
        b = render(NAME, tf_root="terraform-02", tf_implementation="terraform", tf_version="1.17.2")
        self.assertFalse(set(a) & set(b))
        self.assertIn("plan_terraform-01", a)

    def test_every_script_line_is_a_string(self):
        for name, job in self.jobs.items():
            for section in ("before_script", "script", "after_script"):
                for line in job.get(section, []):
                    self.assertIsInstance(line, str, f"{name}.{section}: {line!r}")
            self.assertTrue(job["script"], name)

    def test_jobs_ignore_consumer_defaults_and_set_image_and_tags(self):
        for name, job in self.jobs.items():
            self.assertEqual(job["inherit"], {"default": False}, name)
            self.assertIn("image", job, name)
            self.assertIn("tags", job, name)


class GitLabNames(unittest.TestCase):
    """tf_root is the suffix of every job name and part of the resource group."""

    ROOTS = ("terraform", *COURSE_ROOTS, "0", "a_b-1", LONGEST_ROOT)

    def test_the_ported_grouping_rule_groups_what_gitlab_groups(self):
        for name, group in (("test 1/3", "test"), ("test 1:3", "test"), ("test: [a, b]", "test"),
                            ("test 0 3", "test"), ("plan_terraform-01", "plan_terraform-01")):
            self.assertEqual(GITLAB_PARALLEL_SUFFIX.sub("", name).strip(), group, name)

    def test_gitlab_does_not_group_any_job(self):
        # tf_root allows no space or colon, so GitLab folds no jobs into one graph group.
        for root in self.ROOTS:
            for name in tofu(tf_root=root):
                self.assertEqual(GITLAB_PARALLEL_SUFFIX.sub("", name).strip(), name, name)

    def test_needs_point_at_jobs_of_the_same_root_module(self):
        for root in self.ROOTS:
            jobs = tofu(tf_root=root)
            for name, job in jobs.items():
                for need in job.get("needs", []):
                    self.assertIn(need, jobs, f"{name} needs {need}")
                    self.assertTrue(need.endswith(f"_{root}"), need)

    def test_job_names_and_resource_groups_stay_within_gitlab_limits(self):
        for root in self.ROOTS:
            for name, job in tofu(tf_root=root).items():
                self.assertLessEqual(len(name), GITLAB_MAX_NAME, name)
                if "resource_group" in job:
                    key = job["resource_group"]
                    self.assertEqual(key, f"tf-{root}", name)
                    self.assertLessEqual(len(key), GITLAB_MAX_NAME, name)
                    self.assertRegex(key, GITLAB_RESOURCE_GROUP_KEY, name)

    def test_longest_root_is_the_limit(self):
        tofu(tf_root=LONGEST_ROOT)
        with self.assertRaises(ValueError):
            tofu(tf_root=LONGEST_ROOT + "x")


class Pipelines(unittest.TestCase):
    """Which jobs each pipeline gets, with the consumer's `workflow: rules: - when: always`."""

    def setUp(self):
        self.jobs = tofu()

    def test_every_rule_is_merge_request_or_default_branch(self):
        for name, job in self.jobs.items():
            self.assertTrue(job["rules"], name)
            for rule in job["rules"]:
                self.assertIn(rule["if"], (MR_IF, MAIN_IF), name)

    def test_merge_request_pipeline(self):
        self.assertEqual(set(pipeline(self.jobs, MR)), MR_JOBS)

    def test_default_branch_pipeline(self):
        self.assertEqual(set(pipeline(self.jobs, MAIN_PUSH)), MAIN_JOBS)
        web = {**MAIN_PUSH, "CI_PIPELINE_SOURCE": "web"}
        self.assertEqual(set(pipeline(self.jobs, web)), MAIN_JOBS)

    def test_no_jobs_in_other_branch_and_tag_pipelines(self):
        # `when: always` creates a branch pipeline next to every merge request pipeline: it must stay empty.
        for ctx in ({"CI_PIPELINE_SOURCE": "push", "CI_COMMIT_BRANCH": "feature", "CI_DEFAULT_BRANCH": "main"},
                    {"CI_PIPELINE_SOURCE": "push", "CI_COMMIT_TAG": "v1", "CI_DEFAULT_BRANCH": "main"},
                    {"CI_PIPELINE_SOURCE": "schedule", "CI_COMMIT_BRANCH": "feature", "CI_DEFAULT_BRANCH": "main"},
                    {"CI_PIPELINE_SOURCE": "web", "CI_COMMIT_BRANCH": "feature", "CI_DEFAULT_BRANCH": "main"}):
            self.assertEqual(pipeline(self.jobs, ctx), {}, ctx)

    def test_merge_request_without_root_changes_runs_fmt_only(self):
        self.assertEqual(set(pipeline(self.jobs, MR, changed=["README.md"])), {f"fmt_{R}"})
        self.assertEqual(set(pipeline(self.jobs, MR, changed=[f"{R}/main.tf"])), MR_JOBS)
        self.assertEqual(set(pipeline(self.jobs, MR, changed=["modules/x/main.tf"])), MR_JOBS)

    def test_default_branch_without_root_changes_runs_nothing(self):
        self.assertEqual(pipeline(self.jobs, MAIN_PUSH, changed=["README.md"]), {})
        self.assertEqual(set(pipeline(self.jobs, MAIN_PUSH, changed=[".gitlab-ci.yml"])), MAIN_JOBS)

    def test_changes_rules(self):
        for name, job in self.jobs.items():
            for rule in job["rules"]:
                if name == f"fmt_{R}" and rule["if"] == MR_IF:
                    self.assertNotIn("changes", rule)
                else:
                    self.assertEqual(rule["changes"], CHANGES, name)


class Routing(unittest.TestCase):
    """Merge request jobs on the plan runner, default branch jobs on the apply runner."""

    def setUp(self):
        self.jobs = tofu()

    def test_merge_request_jobs_run_on_the_plan_runner(self):
        tags = pipeline(self.jobs, MR)
        self.assertEqual(set(tags), MR_JOBS)
        for name, job_tags in tags.items():
            self.assertEqual(job_tags, ["protected-branch-false"], name)

    def test_default_branch_jobs_run_on_the_apply_runner(self):
        expected = {name: ["protected-branch-true"] for name in MAIN_JOBS}
        self.assertEqual(pipeline(self.jobs, MAIN_PUSH), expected)

    def test_tags_are_exact(self):
        for name, job in self.jobs.items():
            self.assertEqual(job["tags"], APPLY_TAG if name in FIXED else ROUTED_TAG, name)

    def test_any_other_value_matches_no_runner(self):
        # An unset or unexpected value gives a tag that no runner has.
        unset = {k: v for k, v in MR.items() if k != "CI_COMMIT_REF_PROTECTED"}
        for name, tags in pipeline(self.jobs, unset).items():
            self.assertEqual(tags, ROUTED_TAG, name)
        for value in ("", "TRUE", "1", "yes"):
            for name, tags in pipeline(self.jobs, {**MR, "CI_COMMIT_REF_PROTECTED": value}).items():
                self.assertNotIn(tags[0], RUNNER_TAGS, f"{name} {value!r}")

    def test_merge_request_from_a_protected_branch_uses_the_apply_runner(self):
        # The flag follows the source branch. Only the default branch may be protected (README).
        tags = pipeline(self.jobs, {**MR, "CI_COMMIT_REF_PROTECTED": "true"})
        self.assertTrue(all(t == ["protected-branch-true"] for t in tags.values()), tags)

    def test_no_tag_depends_on_rules_variables(self):
        # GitLab expands tags before rules:variables, so only the predefined variable may appear.
        for name, job in self.jobs.items():
            for rule in job["rules"]:
                self.assertNotIn("variables", rule, name)
            used = {v for tag in job["tags"] for v in re.findall(r"\$\{?(\w+)", tag)}
            self.assertLessEqual(used, {"CI_COMMIT_REF_PROTECTED"}, name)
            self.assertNotIn("CI_COMMIT_REF_PROTECTED", job.get("variables", {}), name)
        self.assertNotIn("IAC_RUNNER_TAG", TEMPLATE.read_text(encoding="utf-8"))

    def test_the_model_ignores_rules_variables_like_gitlab(self):
        # A tag from rules:variables stays literal, so the job would hang.
        job = {"tags": ["$TAG"], "rules": [{"if": MR_IF, "variables": {"TAG": "tf-plan"}}]}
        self.assertEqual(pipeline({"j": job}, MR), {"j": ["$TAG"]})
        job = {"tags": ["$TAG"], "variables": {"TAG": "tf-plan"}, "rules": [{"if": MR_IF}]}
        self.assertEqual(pipeline({"j": job}, MR), {"j": ["tf-plan"]})


class PlanAndApply(unittest.TestCase):
    def setUp(self):
        self.jobs = tofu()
        self.plan = self.jobs[f"plan_{R}"]
        self.apply = self.jobs[f"apply_{R}"]

    def lock_flag(self, source):
        block = next(line for line in self.plan["script"] if line.startswith("case \"$CI_PIPELINE_SOURCE\""))
        result = run_sh(f'CI_PIPELINE_SOURCE={source}\n{block}\necho "$lock"')
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def test_merge_request_plan_does_not_lock_and_every_other_plan_does(self):
        self.assertEqual(self.lock_flag("merge_request_event"), "false")
        for source in ("push", "web", "schedule", ""):
            self.assertEqual(self.lock_flag(source), "true", source)
        self.assertIn("tofu plan -lock=$lock -out=plan.tfplan", self.plan["script"])

    def test_plan_writes_text_json_and_report(self):
        text = script(self.plan)
        self.assertIn("tofu show -no-color plan.tfplan > plan.txt", text)
        self.assertIn("tofu show -json plan.tfplan > plan.json", text)
        self.assertIn("plan-report.json", text)
        self.assertIn("apk add --no-cache --quiet jq", text)

    def test_apply_runs_the_saved_plan_of_the_same_pipeline(self):
        self.assertEqual(self.apply["needs"], [f"plan_{R}", f"checkov_plan_{R}"])
        self.assertEqual(self.apply["script"][-1], "tofu apply plan.tfplan")
        self.assertIn("tofu init -lockfile=readonly", self.apply["script"])
        self.assertNotIn("plan", " ".join(self.apply["script"]).replace("plan.tfplan", ""))

    def test_apply_is_manual_by_default_and_configurable(self):
        self.assertEqual(self.apply["rules"][0]["when"], "manual")
        self.assertNotIn("allow_failure", self.apply["rules"][0])  # blocks the pipeline until applied
        self.assertEqual(tofu(apply_when="on_success")[f"apply_{R}"]["rules"][0]["when"], "on_success")

    def test_plan_apply_and_lock_release_share_one_resource_group(self):
        holders = {n for n, j in self.jobs.items() if "resource_group" in j}
        self.assertEqual(holders, {f"plan_{R}", f"apply_{R}", f"force_release_lock_{R}"})
        self.assertEqual({self.jobs[n]["resource_group"] for n in holders}, {f"tf-{R}"})

    def test_state_changing_jobs_are_not_interruptible(self):
        for action in ("plan", "apply", "force_release_lock"):
            self.assertIs(self.jobs[f"{action}_{R}"]["interruptible"], False, action)

    def test_plan_artifacts_restricted(self):
        artifacts = self.plan["artifacts"]
        self.assertEqual(artifacts["access"], "developer")
        self.assertEqual(artifacts["expire_in"], "1 day")
        self.assertEqual(artifacts["paths"], [f"{R}/{p}" for p in ("plan.tfplan", "plan.txt", "plan.json",
                                                                   "plan-report.json", ".terraform.lock.hcl")])
        self.assertEqual(artifacts["reports"]["terraform"], f"{R}/plan-report.json")

    def test_show_prints_the_plan_text_without_a_binary(self):
        show = self.jobs[f"show_{R}"]
        self.assertEqual(show["needs"], [f"plan_{R}"])
        self.assertEqual(show["script"], [f"cat '{R}/plan.txt'"])
        self.assertNotIn("tf.zip", script(show))

    def test_checkov_jobs(self):
        for action in ("checkov", "checkov_plan"):
            image = self.jobs[f"{action}_{R}"]["image"]
            self.assertEqual(image["entrypoint"], [""], action)
            self.assertIn("@sha256:", image["name"], action)
        self.assertIn(f"checkov -d '{R}' --config-file .checkov.yaml", script(self.jobs[f"checkov_{R}"]))
        scan = script(self.jobs[f"checkov_plan_{R}"])
        for part in ("--framework terraform_plan", f"'{R}/plan.json'",
                     f"--repo-root-for-plan-enrichment '{R}'", "--compact"):
            self.assertIn(part, scan)
        self.assertEqual(self.jobs[f"checkov_plan_{R}"]["needs"], [f"plan_{R}"])

    def test_tflint_uses_project_config_and_checksum(self):
        text = script(self.jobs[f"tflint_{R}"])
        self.assertIn("tflint --init", text)
        self.assertIn('--config "$CI_PROJECT_DIR/.tflint.hcl"', text)
        self.assertIn("sha256sum -c", text)

    def test_validate_does_not_touch_the_backend(self):
        text = script(self.jobs[f"validate_{R}"])
        self.assertIn("tofu init -backend=false", text)
        self.assertIn("tofu validate", text)


class LockRelease(unittest.TestCase):
    def setUp(self):
        self.jobs = tofu()
        self.job = self.jobs[f"force_release_lock_{R}"]

    def test_manual_optional_default_branch_only(self):
        self.assertEqual(len(self.job["rules"]), 1)
        rule = self.job["rules"][0]
        self.assertEqual(rule["if"], MAIN_IF)
        self.assertEqual(rule["when"], "manual")
        self.assertIs(rule["allow_failure"], True)  # an unused button must not block the pipeline
        self.assertEqual(self.job["needs"], [])
        self.assertIn("Release the state lock", self.job["manual_confirmation"])

    def test_deletes_the_lock_of_this_state_only(self):
        self.assertEqual(state_address_lines(self.job), state_address_lines(self.jobs[f"apply_{R}"]))
        curl = self.job["script"][0]
        self.assertTrue(curl.startswith("curl --fail-with-body"))
        self.assertIn("--request DELETE", curl)
        self.assertIn('"${TF_HTTP_UNLOCK_ADDRESS}"', curl)
        self.assertIn('--user "${TF_HTTP_USERNAME}:${TF_HTTP_PASSWORD}"', curl)

    def test_needs_no_binary(self):
        self.assertNotIn("tf.zip", script(self.job))
        self.assertNotIn("tofu", " ".join(all_lines(self.job)))


class StateAddress(unittest.TestCase):
    ENV = {"CI_API_V4_URL": "https://gitlab.example/api/v4", "CI_PROJECT_ID": "7", "CI_JOB_TOKEN": "x",
           "PATH": "/usr/bin:/bin"}

    def backend(self, root=R):
        lines = state_address_lines(tofu(tf_root=root)[f"plan_{root}"])
        self.assertEqual(len(lines), 2)
        names = ("ADDRESS", "LOCK_ADDRESS", "UNLOCK_ADDRESS", "LOCK_METHOD", "UNLOCK_METHOD", "USERNAME", "PASSWORD")
        echo = " ".join(f'"$TF_HTTP_{n}"' for n in names)
        result = run_sh("\n".join(lines) + f"\nprintf '%s\\n' {echo}", env=self.ENV)
        self.assertEqual(result.returncode, 0, result.stderr)
        return dict(zip(names, result.stdout.splitlines()))

    def test_state_name_is_tf_root(self):
        prefix = "https://gitlab.example/api/v4/projects/7/terraform/state/"
        self.assertEqual(self.backend()["ADDRESS"], prefix + "terraform")
        self.assertEqual(self.backend("terraform-07")["ADDRESS"], prefix + "terraform-07")

    def test_lock_and_credentials(self):
        backend = self.backend()
        self.assertEqual(backend["LOCK_ADDRESS"], backend["ADDRESS"] + "/lock")
        self.assertEqual(backend["UNLOCK_ADDRESS"], backend["ADDRESS"] + "/lock")
        self.assertEqual((backend["LOCK_METHOD"], backend["UNLOCK_METHOD"]), ("POST", "DELETE"))
        self.assertEqual((backend["USERNAME"], backend["PASSWORD"]), ("gitlab-ci-token", "x"))

    def test_values_are_literals_not_job_variables(self):
        # CI/CD variables outrank job variables, so none of these may be job variables.
        for name, job in tofu().items():
            self.assertLessEqual(set(job.get("variables", {})), ALLOWED_JOB_VARIABLES, name)
        raw = TEMPLATE.read_text(encoding="utf-8")
        for forbidden in ("TF_STATE_NAME", "TF_ROOT:", "TF_VERSION", "TF_SHA256"):
            self.assertNotIn(forbidden, raw)

    def test_automation_variables(self):
        for action in ("fmt", "validate", "plan", "apply"):
            variables = tofu()[f"{action}_{R}"]["variables"]
            self.assertEqual(variables, {"TF_IN_AUTOMATION": "true", "TF_INPUT": "false",
                                         "CHECKPOINT_DISABLE": "1"}, action)


class Install(unittest.TestCase):
    def resolve(self, jobs):
        case = install_block(jobs).split("esac")[0] + "esac"
        result = run_sh(case + '\necho "$tf_url $tf_sha256"')
        return result.returncode, result.stdout.strip(), result.stderr

    def run_install(self, jobs, zip_content):
        """Run the install block with wget and unzip stubbed, under set -e as the runner does."""
        with tempfile.TemporaryDirectory() as tmp:
            block = install_block(jobs).replace("/tmp/tf.zip", f"{tmp}/tf.zip").replace("/usr/local/bin", tmp)
            stubs = (f'wget() {{ printf "%s" "{zip_content}" > "$3"; }}\n'
                     'unzip() { echo UNZIPPED; }\ntofu() { echo "ran tofu $*"; }\n')
            return run_sh("set -e\n" + stubs + block)

    def test_each_supported_pair_has_url_and_checksum(self):
        code, out, _ = self.resolve(tofu())
        self.assertEqual(code, 0)
        self.assertEqual(out, "https://github.com/opentofu/opentofu/releases/download/v1.13.10/"
                              f"tofu_1.13.10_linux_amd64.zip {TOFU_SHA}")
        code, out, _ = self.resolve(terraform())
        self.assertEqual(code, 0)
        self.assertEqual(out, "https://releases.hashicorp.com/terraform/1.17.2/"
                              f"terraform_1.17.2_linux_amd64.zip {TERRAFORM_SHA}")

    def test_unsupported_pair_fails_before_download(self):
        for jobs in (tofu(tf_version="1.17.2"), terraform(tf_version="1.13.10")):
            code, out, err = self.resolve(jobs)
            self.assertEqual(code, 1)
            self.assertIn("has no checksum", err)

    def test_download_is_checksum_verified_and_unzips_the_chosen_binary(self):
        for jobs, binary in ((tofu(), "tofu"), (terraform(), "terraform")):
            lines = install_block(jobs).splitlines()
            self.assertIn('wget -q -O /tmp/tf.zip "$tf_url"', lines)
            self.assertIn('echo "$tf_sha256  /tmp/tf.zip" | sha256sum -c -', lines)
            self.assertIn(f"unzip -o -q /tmp/tf.zip '{binary}' -d /usr/local/bin", lines)
            self.assertEqual(lines[-1], f"{binary} version")

    @unittest.skipUnless(shutil.which("sha256sum"), "needs sha256sum")
    def test_wrong_checksum_stops_before_unzip(self):
        result = self.run_install(tofu(), "not the release zip")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("UNZIPPED", result.stdout)

    def test_install_block_exists_once_and_is_shared(self):
        raw = TEMPLATE.read_text(encoding="utf-8")
        self.assertEqual(raw.count("/tmp/tf.zip"), 3)  # wget, sha256sum, unzip
        self.assertEqual(len(re.findall(r"^\s*before_script: &\w+", raw, re.MULTILINE)), 1)
        jobs = tofu()
        install = install_block(jobs)
        setup = jobs[f"validate_{R}"]["before_script"]
        self.assertEqual(setup[0], install)
        self.assertEqual(len(setup), 4)  # install, git, state address, lock settings
        self.assertEqual(jobs[f"plan_{R}"]["before_script"], setup)
        self.assertEqual(jobs[f"apply_{R}"]["before_script"], setup)

    def test_commands_follow_tf_implementation(self):
        for jobs, binary, other in ((tofu(), "tofu", "terraform"), (terraform(), "terraform", "tofu")):
            commands = [line for job in jobs.values() for line in all_lines(job)]
            self.assertTrue(any(line.startswith(f"{binary} init") for line in commands))
            self.assertFalse([line for line in commands if line.startswith(f"{other} ")], binary)
            self.assertNotIn(f"{other} test", "\n".join(commands))

    def test_fmt_checks_the_root_module_and_modules(self):
        job = tofu()[f"fmt_{R}"]
        self.assertEqual(job["script"][0], f"tofu fmt -check -recursive -diff '{R}'")
        self.assertIn("tofu fmt -check -recursive -diff modules", job["script"][1])
        for forbidden in ("tofu init", "TF_HTTP", "apk add", "CI_JOB_TOKEN", "STATE_NAME"):
            self.assertNotIn(forbidden, script(job))


class Terragrunt(unittest.TestCase):
    """The guard sits in fmt, which runs whenever plan runs."""

    def test_only_fmt_has_the_guard(self):
        for jobs in (tofu(), tofu(use_terragrunt=True)):
            for name, job in jobs.items():
                has_guard = any("use_terragrunt" in line for line in all_lines(job))
                self.assertEqual(has_guard, name == f"fmt_{R}", name)
            self.assertIn("use_terragrunt: true is not supported", jobs[f"fmt_{R}"]["before_script"][0])

    def test_fmt_runs_wherever_plan_runs(self):
        jobs = tofu()
        for ctx in (MR, MAIN_PUSH):
            for changed in (None, ["README.md"], [f"{R}/main.tf"], ["modules/x/main.tf"]):
                created = pipeline(jobs, ctx, changed)
                if f"plan_{R}" in created:
                    self.assertIn(f"fmt_{R}", created, (ctx, changed))

    def test_false_passes_and_true_fails_clearly(self):
        ok = run_sh(tofu()[f"fmt_{R}"]["before_script"][0])
        self.assertEqual(ok.returncode, 0, ok.stderr)
        bad = run_sh(tofu(use_terragrunt=True)[f"fmt_{R}"]["before_script"][0])
        self.assertEqual(bad.returncode, 1)
        self.assertIn("use_terragrunt: true is not supported", bad.stderr)


class NativeTests(unittest.TestCase):
    """tofu test runs only in merge requests, on the read-only plan runner."""

    def run_block(self, source, with_tests=True):
        block = next(line for line in tofu()[f"validate_{R}"]["script"] if "tofu test" in line)
        with tempfile.TemporaryDirectory() as tmp:
            if with_tests:
                Path(tmp, "tests").mkdir()
            result = run_sh(f'tofu() {{ echo "ran tofu $*"; }}\nCI_PIPELINE_SOURCE={source}\n{block}', cwd=tmp)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def test_runs_in_merge_requests_with_tests(self):
        self.assertEqual(self.run_block("merge_request_event"), "ran tofu test")
        self.assertEqual(self.run_block("merge_request_event", with_tests=False), "")

    def test_never_runs_elsewhere(self):
        for source in ("push", "web", "schedule", ""):
            self.assertEqual(self.run_block(source), "", source)

    def test_only_the_validate_job_runs_tests(self):
        for name, job in tofu().items():
            if name != f"validate_{R}":
                self.assertNotIn("tofu test", script(job), name)


class Hygiene(unittest.TestCase):
    def test_no_credentials_or_bypasses_in_template(self):
        raw = TEMPLATE.read_text(encoding="utf-8")
        for forbidden in ("ARM_CLIENT_SECRET", "ARM_CLIENT_CERTIFICATE_PASSWORD", "ARM_USE_MSI",
                          "-auto-approve", "privileged"):
            self.assertNotIn(forbidden, raw)

    def test_no_features_newer_than_gitlab_17_1(self):
        raw = TEMPLATE.read_text(encoding="utf-8")
        self.assertNotIn("expand_vars", raw)
        self.assertNotIn("$[[ component.", raw)
        self.assertNotRegex(raw, r"\|\s*(split|default|posix_escape|truncate)\b")
        for definition in load_spec(NAME).values():
            self.assertNotIn("rules", definition)


class ComponentProjectCi(unittest.TestCase):
    def setUp(self):
        self.ci = yaml.safe_load((ROOT / ".gitlab-ci.yml").read_text(encoding="utf-8"))
        self.job = self.ci["test"]

    def test_test_job_runs_on_the_lint_runner(self):
        self.assertEqual(self.job["tags"], ["ci-lint"])
        self.assertIn(self.job["stage"], self.ci["stages"])
        self.assertEqual(self.job["inherit"], {"default": False})

    def test_image_is_pinned_by_tag_and_digest(self):
        self.assertRegex(self.job["image"], r"^python:3\.13-alpine@sha256:[0-9a-f]{64}$")

    def test_pyyaml_is_pinned_and_tests_run(self):
        text = "\n".join(self.job["script"])
        self.assertRegex(text, r"pip install .*PyYAML==\d+\.\d+\.\d+")
        self.assertIn("python -m unittest discover -s tests -v", text)

    def test_rules_cover_merge_requests_default_branch_and_tags(self):
        conditions = [rule["if"] for rule in self.job["rules"]]
        self.assertEqual(conditions, [MR_IF, MAIN_IF, "$CI_COMMIT_TAG"])

    def test_no_secrets_in_ci_file(self):
        raw = (ROOT / ".gitlab-ci.yml").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"(?i)password|secret|token", raw))


if __name__ == "__main__":
    unittest.main()
