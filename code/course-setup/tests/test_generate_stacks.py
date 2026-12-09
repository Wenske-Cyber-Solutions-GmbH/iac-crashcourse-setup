import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from harness import COURSE_SETTINGS  # noqa: F401 (sets the course settings for subprocesses)

REPO = Path(__file__).resolve().parents[1]
GENERATOR = REPO / "setup" / "lab5" / "generate_stacks.py"
# Pinned OpenTofu under ~/.local/opt unless TOFU names another binary.
TOFU = Path(os.environ.get("TOFU", Path.home() / ".local/opt/opentofu/1.13.10/tofu"))
TF_VERSION = "1.13.10"
YAML_PYTHON = Path("/opt/homebrew/Cellar/checkov/3.4.11/libexec/bin/python")
TAG = "v1.0.0"
GROUPS = {"00": "rg-course-00", "01": "rg-course-01", "07": "rg-course-07", "12": "rg-course-12"}
COMPONENT_RE = re.compile(r"^\$CI_SERVER_FQDN/iac-template/opentofu-pipeline/validate-plan-apply@v\d+\.\d+\.\d+$")
# The four inputs of the reference consumer file; the rest are component defaults.
INPUT_KEYS = {"tf_root", "tf_implementation", "tf_version", "use_terragrunt"}
STAGES = ["validate", "plan", "review", "apply", "cleanup"]


class GenerateCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.repo = self.dir / "repo"
        self.repo.mkdir()

    def groups_file(self, groups=GROUPS):
        path = self.dir / "groups.json"
        path.write_text(json.dumps(groups))
        return path

    def run_generator(self, groups=GROUPS, tag=TAG, extra=()):
        return subprocess.run(
            [sys.executable, str(GENERATOR), "--groups", str(self.groups_file(groups)),
             "--tag", tag, "--repo", str(self.repo), *extra],
            capture_output=True,
            text=True,
        )

    def generate(self, **kwargs):
        result = self.run_generator(**kwargs)
        self.assertEqual(result.returncode, 0, result.stderr)

    def ci_text(self):
        return (self.repo / ".gitlab-ci.yml").read_text()

    def stack(self, nn, name):
        return (self.repo / f"terraform-{nn}" / name).read_text()

    def load_yaml(self, text):
        try:
            import yaml  # type: ignore
            return yaml.safe_load(text)
        except ImportError:
            pass
        if YAML_PYTHON.exists():
            result = subprocess.run(
                [str(YAML_PYTHON), "-c",
                 "import sys, json, yaml; print(json.dumps(yaml.safe_load(sys.stdin.read())))"],
                input=text, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)
        self.skipTest("no YAML parser available (PyYAML or the checkov Python)")


class CiTests(GenerateCase):
    def test_one_include_per_participant(self):
        self.generate()
        doc = self.load_yaml(self.ci_text())
        roots = [item["inputs"]["tf_root"] for item in doc["include"]]
        self.assertEqual(roots, [f"terraform-{nn}" for nn in sorted(GROUPS)])
        self.assertEqual(len(doc["include"]), len(GROUPS))

    def test_all_components_pinned_to_tag(self):
        self.generate()
        doc = self.load_yaml(self.ci_text())
        for item in doc["include"]:
            self.assertRegex(item["component"], COMPONENT_RE)
            self.assertTrue(item["component"].endswith("@" + TAG), item["component"])

    def test_rejects_unpinned_tag(self):
        # Only pinned v1.x release tags; another major would change the inputs.
        for bad in ("main", "v1.1", "1.1.0", "v1.1.0-rc1", "latest", "v2.0.0", "v0.9.0"):
            with self.subTest(tag=bad):
                self.assertNotEqual(self.run_generator(tag=bad).returncode, 0)

    def test_workflow_and_stages_match_the_reference_shape(self):
        self.generate()
        doc = self.load_yaml(self.ci_text())
        self.assertEqual(list(doc), ["workflow", "stages", "include"])
        self.assertEqual(doc["workflow"], {"rules": [{"when": "always"}]})
        self.assertEqual(doc["stages"], STAGES)
        self.assertNotIn("repo-checks", self.ci_text())

    def test_exactly_the_four_reference_inputs(self):
        self.generate()
        for item in self.load_yaml(self.ci_text())["include"]:
            self.assertEqual(set(item), {"component", "inputs"})
            self.assertEqual(set(item["inputs"]), INPUT_KEYS)
            self.assertEqual(item["inputs"]["tf_implementation"], "tofu")
            self.assertEqual(item["inputs"]["tf_version"], TF_VERSION)
            self.assertIs(item["inputs"]["use_terragrunt"], False)

    def test_generated_ci_passes_lint(self):
        self.generate()
        text = self.ci_text()
        self.assertTrue(text.startswith("---\n"))
        self.assertNotIn("\t", text)
        doc = self.load_yaml(text)
        self.assertIsInstance(doc["include"], list)
        for item in doc["include"]:
            self.assertIsInstance(item["component"], str)
            self.assertIsInstance(item["inputs"]["tf_root"], str)
            self.assertRegex(item["inputs"]["tf_root"], r"^terraform-[0-9]{2}$")
            self.assertIsInstance(item["inputs"]["tf_version"], str)
        for key, value in doc.items():
            if isinstance(value, dict) and "script" in value:
                for line in value["script"]:
                    self.assertIsInstance(line, str)

    def test_stack_names_match_participant_numbers(self):
        self.generate()
        dirs = sorted(p.name for p in self.repo.iterdir() if p.is_dir())
        self.assertEqual(dirs, [f"terraform-{nn}" for nn in sorted(GROUPS)])
        for item in self.load_yaml(self.ci_text())["include"]:
            self.assertTrue((self.repo / item["inputs"]["tf_root"]).is_dir())

    def test_ci_order_is_numeric_independent_of_input_order(self):
        self.generate(groups={"12": "rg-course-12", "01": "rg-course-01"})
        roots = [i["inputs"]["tf_root"] for i in self.load_yaml(self.ci_text())["include"]]
        self.assertEqual(roots, ["terraform-01", "terraform-12"])

    def test_tf_root_is_one_plain_folder_name(self):
        # The component refuses slashes; job and state names are the folder name.
        self.generate(extra=("--capstone-source", str(CAPSTONE_SRC)))
        for item in self.load_yaml(self.ci_text())["include"]:
            self.assertNotIn("/", item["inputs"]["tf_root"])
        self.assertFalse((self.repo / "stacks").exists())


class StackTests(GenerateCase):
    def test_stack_files_written(self):
        self.generate()
        for nn in GROUPS:
            names = sorted(p.name for p in (self.repo / f"terraform-{nn}").iterdir())
            self.assertEqual(names, ["main.tf", "outputs.tf", "providers.tf", "variables.tf", "versions.tf"])

    def test_stack_sets_group_in_code_not_variable(self):
        self.generate()
        for nn, group in GROUPS.items():
            with self.subTest(nn=nn):
                self.assertNotIn('variable "resource_group_name"', self.stack(nn, "variables.tf"))
                self.assertIn(f'resource_group_name = "{group}"', self.stack(nn, "main.tf"))
                self.assertRegex(self.stack(nn, "main.tf"), r"(?s)locals \{[^}]*resource_group_name")
                self.assertIn("name = local.resource_group_name", self.stack(nn, "main.tf"))
                self.assertNotIn("var.resource_group_name", self.stack(nn, "main.tf"))

    def test_no_project_wide_group_variable(self):
        self.generate()
        candidates = list(self.repo.rglob("*"))
        candidates += list((REPO / "setup").rglob("*"))
        candidates += [REPO.parents[1] / "exercises" / "basics" / "06-merge-request" / "README.md",
                       REPO.parent / "azure-infra-course" / "README.md"]
        checked = 0
        for path in candidates:
            if path.is_file() and ".terraform" not in path.parts and path.suffix not in {".lock", ".hcl"} \
                    and path.name != "test_generate_stacks.py":
                try:
                    text = path.read_text()
                except UnicodeDecodeError:
                    continue
                checked += 1
                self.assertNotIn("TF_VAR_resource_group_name", text, str(path))
        self.assertGreater(checked, 5)

    def test_names_are_unique_per_participant(self):
        self.generate()
        for nn in GROUPS:
            self.assertIn(f'suffix  = ["course", "{nn}"]', self.stack(nn, "main.tf"))

    def test_address_space_per_participant(self):
        self.generate()
        for nn in GROUPS:
            variables = self.stack(nn, "variables.tf")
            self.assertIn(f'default     = ["10.40.{int(nn)}.0/24"]', variables)
            self.assertIn(f'default     = ["10.40.{int(nn)}.0/26"]', variables)
        self.assertNotIn("10.20.", self.stack("07", "variables.tf"))

    def test_tags_follow_course_convention(self):
        self.generate()
        main = self.stack("07", "main.tf")
        self.assertIn('managed_by  = "opentofu"', main)
        self.assertIn('course      = "iac-crash-course"', main)
        self.assertIn('participant = "07"', main)

    def test_provider_and_versions_match_template(self):
        self.generate()
        self.assertIn('version = "~> 4.81"', self.stack("00", "versions.tf"))
        self.assertIn('required_version = ">= 1.9.0, < 2.0.0"', self.stack("00", "versions.tf"))
        self.assertIn('backend "http" {}', self.stack("00", "versions.tf"))
        self.assertIn('resource_provider_registrations = "none"', self.stack("00", "providers.tf"))
        self.assertIn('version = "~> 0.4"', self.stack("00", "main.tf"))
        self.assertIn("#checkov:skip=CKV_TF_1:", self.stack("00", "main.tf"))

    def test_rejects_bad_participant_number_or_group(self):
        for groups in ({"1": "rg-course-01"}, {"001": "rg-course-01"}, {"ab": "rg-course-ab"},
                       {"01": ""}, {"01": 'rg"x'}, {"01": "rg-course-02"}, {}):
            with self.subTest(groups=groups):
                self.assertNotEqual(self.run_generator(groups=groups).returncode, 0)

    def test_highest_participant_number_fits_address_plan(self):
        self.generate(groups={"99": "rg-course-99"})
        self.assertIn("10.40.99.0/24", self.stack("99", "variables.tf"))

    def test_existing_stacks_of_other_participants_are_replaced_only_for_listed(self):
        (self.repo / "terraform-05").mkdir(parents=True)
        (self.repo / "terraform-05" / "main.tf").write_text("# participant work\n")
        self.generate()
        self.assertEqual(self.stack("05", "main.tf"), "# participant work\n")

    def test_existing_stack_of_listed_participant_is_kept(self):
        self.generate(groups={"07": "rg-course-07"})
        main = self.repo / "terraform-07" / "main.tf"
        main.write_text(main.read_text() + "\n# lab 5 change by participant\n")
        result = subprocess.run(
            [sys.executable, str(GENERATOR), "--groups", str(self.groups_file({"07": "rg-course-07"})),
             "--tag", TAG, "--repo", str(self.repo)],
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("# lab 5 change by participant", main.read_text())
        self.assertIn("kept existing terraform-07", result.stdout)

    def test_overwrite_stacks_rewrites_listed_stack(self):
        self.generate(groups={"07": "rg-course-07"})
        main = self.repo / "terraform-07" / "main.tf"
        original = main.read_text()
        main.write_text(original + "\n# lab 5 change by participant\n")
        result = subprocess.run(
            [sys.executable, str(GENERATOR), "--groups", str(self.groups_file({"07": "rg-course-07"})),
             "--tag", TAG, "--repo", str(self.repo), "--overwrite"],
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(main.read_text(), original)

    def test_idempotent(self):
        self.generate()
        first = {p: p.read_text() for p in self.repo.rglob("*") if p.is_file()}
        self.generate()
        second = {p: p.read_text() for p in self.repo.rglob("*") if p.is_file()}
        self.assertEqual(first, second)

    @unittest.skipUnless(TOFU.exists(), "tofu binary missing")
    def test_generated_stack_passes_fmt_and_validate(self):
        self.generate(groups={"07": "rg-course-07"})
        stack = self.repo / "terraform-07"
        fmt = subprocess.run([str(TOFU), "fmt", "-check", "-recursive"], cwd=stack, capture_output=True, text=True)
        self.assertEqual(fmt.returncode, 0, fmt.stdout + fmt.stderr)
        try:
            init = subprocess.run([str(TOFU), "init", "-backend=false", "-input=false"], cwd=stack,
                                  capture_output=True, text=True, timeout=300)
            self.assertEqual(init.returncode, 0, init.stdout + init.stderr)
            val = subprocess.run([str(TOFU), "validate"], cwd=stack, capture_output=True, text=True, timeout=120)
            self.assertEqual(val.returncode, 0, val.stdout + val.stderr)
        finally:
            shutil.rmtree(stack / ".terraform", ignore_errors=True)
            (stack / ".terraform.lock.hcl").unlink(missing_ok=True)


CAPSTONE_SRC = REPO.parents[1] / "exercises" / "extra" / "06-capstone" / "start"
CAPSTONE_ROOT_RE = re.compile(r"^terraform-[0-9]{2}(-capstone)?$")


def tree(root):
    return {
        str(p.relative_to(root)): p.read_text()
        for p in sorted(root.rglob("*"))
        if p.is_file() and ".terraform" not in p.parts
    }


class CapstoneTests(GenerateCase):
    def capstone(self, groups=GROUPS):
        self.generate(groups=groups, extra=("--capstone-source", str(CAPSTONE_SRC)))

    def test_off_by_default(self):
        self.generate()
        self.assertNotIn("capstone", self.ci_text())
        self.assertEqual(sorted(p.name for p in self.repo.iterdir() if p.is_dir()),
                         [f"terraform-{nn}" for nn in sorted(GROUPS)])

    def test_one_extra_pinned_include_per_participant(self):
        self.capstone()
        includes = self.load_yaml(self.ci_text())["include"]
        roots = [i["inputs"]["tf_root"] for i in includes]
        expected = []
        for nn in sorted(GROUPS):
            expected += [f"terraform-{nn}", f"terraform-{nn}-capstone"]
        self.assertEqual(roots, expected)
        for item in includes:
            self.assertRegex(item["inputs"]["tf_root"], CAPSTONE_ROOT_RE)
            self.assertRegex(item["component"], COMPONENT_RE)
            self.assertTrue(item["component"].endswith("@" + TAG))
            self.assertEqual(set(item["inputs"]), INPUT_KEYS)

    def test_participant_tf_is_rendered_with_literals(self):
        self.capstone()
        for nn, group in GROUPS.items():
            with self.subTest(nn=nn):
                text = (self.repo / f"terraform-{nn}-capstone" / "participant.tf").read_text()
                self.assertIn(f'resource_group_name = "{group}"', text)
                self.assertIn(f'participant         = "{nn}"', text)
                self.assertNotIn("variable ", text)
                self.assertIn("Do not change", text)

    def test_no_group_or_participant_variable_in_rendered_stack(self):
        self.capstone()
        for nn in GROUPS:
            # The module's own variables are its interface, not stack inputs.
            for path in (self.repo / f"terraform-{nn}-capstone").glob("*.tf"):
                text = path.read_text()
                self.assertNotIn('variable "resource_group_name"', text, str(path))
                self.assertNotIn('variable "participant"', text, str(path))
                self.assertNotIn("var.resource_group_name", text, str(path))
                self.assertNotIn("var.participant", text, str(path))

    def test_rendered_equals_start_apart_from_participant_tf(self):
        self.capstone()
        source = tree(CAPSTONE_SRC)
        source.pop("participant.tf")
        for nn in GROUPS:
            rendered = tree(self.repo / f"terraform-{nn}-capstone")
            rendered.pop("participant.tf")
            self.assertEqual(rendered, source)

    def test_no_tests_dir_or_terraform_state_copied(self):
        # start/ may be used from a checkout with leftovers: plant them and check they are skipped.
        (self.dir / "src").mkdir()
        shutil.copytree(CAPSTONE_SRC, self.dir / "src" / "start")
        # exist_ok: the real start/ may already carry these after a local tofu init.
        (self.dir / "src" / "start" / ".terraform").mkdir(exist_ok=True)
        (self.dir / "src" / "start" / ".terraform.lock.hcl").write_text("x")
        (self.dir / "src" / "start" / "tests").mkdir(exist_ok=True)
        self.generate(extra=("--capstone-source", str(self.dir / "src" / "start")))
        names = {p.name for p in (self.repo / "terraform-07-capstone").rglob("*")}
        self.assertNotIn("tests", names)
        self.assertNotIn(".terraform", names)
        self.assertNotIn(".terraform.lock.hcl", names)
        self.assertIn("participant.tf", names)

    def test_existing_capstone_folder_is_kept(self):
        keep = self.repo / "terraform-07-capstone"
        keep.mkdir(parents=True)
        (keep / "main.tf").write_text("# participant work\n")
        result = subprocess.run(
            [sys.executable, str(GENERATOR), "--groups", str(self.groups_file()), "--tag", TAG,
             "--repo", str(self.repo), "--capstone-source", str(CAPSTONE_SRC)],
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((keep / "main.tf").read_text(), "# participant work\n")
        self.assertEqual([p.name for p in keep.iterdir()], ["main.tf"])
        self.assertIn("kept", result.stdout)
        self.assertIn("07-capstone", result.stdout)
        # the include is still written
        roots = [i["inputs"]["tf_root"] for i in self.load_yaml(self.ci_text())["include"]]
        self.assertIn("terraform-07-capstone", roots)

    def test_idempotent_rerun_keeps_participant_changes(self):
        self.capstone()
        main = self.repo / "terraform-07-capstone" / "main.tf"
        main.write_text(main.read_text() + "\n# added by participant\n")
        self.capstone()
        self.assertIn("# added by participant", main.read_text())

    def test_bad_source_fails_clearly(self):
        for src in (self.dir / "missing", self.dir):
            with self.subTest(src=str(src)):
                result = self.run_generator(extra=("--capstone-source", str(src)))
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("Traceback", result.stderr)
                self.assertIn("capstone", result.stderr)

    @unittest.skipUnless(TOFU.exists(), "tofu binary missing")
    def test_rendered_capstone_passes_fmt_and_validate(self):
        self.capstone(groups={"07": "rg-course-07"})
        stack = self.repo / "terraform-07-capstone"
        fmt = subprocess.run([str(TOFU), "fmt", "-check", "-recursive"], cwd=stack, capture_output=True, text=True)
        self.assertEqual(fmt.returncode, 0, fmt.stdout + fmt.stderr)
        init = subprocess.run([str(TOFU), "init", "-backend=false", "-input=false"], cwd=stack,
                              capture_output=True, text=True, timeout=300)
        self.assertEqual(init.returncode, 0, init.stdout + init.stderr)
        val = subprocess.run([str(TOFU), "validate"], cwd=stack, capture_output=True, text=True, timeout=120)
        self.assertEqual(val.returncode, 0, val.stdout + val.stderr)

    @unittest.skipUnless(TOFU.exists(), "tofu binary missing")
    def test_rendered_capstone_needs_only_subscription_id(self):
        # The pipeline sets TF_VAR_subscription_id only: every other variable needs a default.
        self.capstone(groups={"07": "rg-course-07"})
        stack = self.repo / "terraform-07-capstone"
        text = "\n".join(p.read_text() for p in stack.glob("*.tf"))
        names = re.findall(r'variable "([a-z_]+)"', text)
        for name in names:
            if name == "subscription_id":
                continue
            block = text.split(f'variable "{name}"', 1)[1].split("\n}\n", 1)[0]
            self.assertIn("default", block, name)


class GroupsInputTests(GenerateCase):
    def test_accepts_tofu_output_json_with_wrapper(self):
        # `tofu output -json` wraps each output as {"value": ..., "type": ...}.
        path = self.dir / "out.json"
        path.write_text(json.dumps({"participant_resource_groups": {"value": GROUPS, "type": ["map", "string"]}}))
        result = subprocess.run(
            [sys.executable, str(GENERATOR), "--groups", str(path), "--tag", TAG, "--repo", str(self.repo)],
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len([p for p in self.repo.iterdir() if p.is_dir()]), len(GROUPS))

    def test_missing_file_fails_clearly(self):
        result = subprocess.run(
            [sys.executable, str(GENERATOR), "--groups", str(self.dir / "nope.json"), "--tag", TAG,
             "--repo", str(self.repo)], capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("Traceback", result.stderr)


if __name__ == "__main__":
    unittest.main()
