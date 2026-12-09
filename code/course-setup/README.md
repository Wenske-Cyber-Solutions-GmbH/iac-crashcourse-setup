# course-internal

Internal tools and material of the trainer for the IaC crash course.
This repository is private and not meant for participants.

For the course day: `docs/trainer/quick-guide.md` (with the exercises in
`course-labs/basics/`) and `trainer/runbook.md` (setup and teardown). The
notes `trainer/00-why.md` to `trainer/06-next-steps.md` go with the slides,
one per block, with the demos.

## Check script for the exercises

`checks/check_labs.py` checks all exercises in `repos/course-labs/basics` and
`repos/course-labs/extra`. For each exercise and each folder (`start`,
`solution`) it runs `tofu fmt -check -recursive`,
`tofu init -backend=false` and `tofu validate`; for `solution` it also runs
`tofu test`, tflint and Checkov (configuration from `repos/azure-infra`).
The exit code is 0 only if every selected exercise passes.

```text
python3 checks/check_labs.py [--lab [GRUPPE/]NN] [--tofu PFAD] [--tflint PFAD]
```

`--lab 02` checks `basics/02-…` and `extra/02-…`, `--lab basics/02` only the
first. The output has one line per exercise:
`lab | fmt | validate | test | tflint | checkov | sandbox`. The `sandbox`
column shows the date of the last approved apply/destroy run from
`checks/results.json`, or `never`.

## Tests

```text
python3 -m unittest discover -s tests -v
```

Requirements: OpenTofu 1.13.10, tflint 0.66.0 (once:
`tflint --init --config <path>/.tflint.hcl`) and Checkov. The default paths
are at the top of `checks/check_labs.py` and can be changed by argument.

## Sandbox runs (trainer)

Run anything against Azure only after approval. All commands use the Azure CLI
profile in `AZURE_CONFIG_DIR` (default `~/.azure`). All paths start from
`code/course-setup`.

Integration test per exercise (apply and destroy in `rg-course-00`). Initialise
once without a backend first, otherwise `tofu test` aborts in the exercises
with `backend "http" {}` (in `extra/` from exercise 3):

```text
cd ../course-labs/extra/<NN-exercise>/solution
tofu init -backend=false
tofu test -test-directory=tests/integration
```

These runs and `checks/check_labs.py` leave `.terraform/` and
`.terraform.lock.hcl` in the exercise folders. `.terraform/` is ignored by
Git, the lock files are not: `basics/02`, `03` and `05` as well as `extra/01`
to `04` ship their lock files (before a commit, check that only intended
changes show up), the capstone (`extra/06-capstone`) deliberately ships none.
Delete lock files created there, never commit them.

The scripts in `setup/` and `checks/run_load_test.sh` need `GITLAB_VM_RG`,
`GITLAB_VM_NAME` and `AZ_SUBSCRIPTION` in the same terminal; the runner
scripts also need `RUNNER_VM_RG`, `PLAN_VM_NAME` and `APPLY_VM_NAME`
(`setup/README.md`, top).

Migration check in `extra/`, lab 2 to lab 3 and lab 3 to lab 4 (without a
backend; exit code 0 only if the plan deletes or replaces nothing):

```text
python3 checks/migration_check.py \
  --from <Lab 2>/solution --to <Lab 3>/solution \
  --var-file <file with variables> --var resource_group_name=rg-course-00
```

Exit codes: 0 passed, 1 plan deletes or replaces, 2 wrong call,
3 tool error or leftovers in Azure.

### Run aborted or crashed

`migration_check.py` cleans up by itself on error, Ctrl+C, SIGTERM and SIGHUP
(SIGKILL cannot be caught). It prints the path of the temporary working
folder to stderr right at the start. The local state is in `migration-check-*`
in the system temp folder, subfolder `from/`.

1. Open the folder: `cd <path>/from`
2. Destroy by hand, with the same variables as in the run:
   `tofu destroy -var-file <file> -var resource_group_name=rg-course-00`
3. Then check the participant resource group with `setup/list_leftovers.py`
   (input described there). After a timeout or abort this applies even if
   the cleanup was reported: a tofu that was killed hard can no longer save
   its last state.
