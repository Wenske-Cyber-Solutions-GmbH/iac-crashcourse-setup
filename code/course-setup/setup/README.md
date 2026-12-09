# Course setup: rebuild from zero

This builds the whole course environment for 12 participants (`01` to `12`)
plus the trainer's test participant `00`, in any Entra tenant, Azure
subscription and GitLab instance. The settings live in `setup/course.env`;
the participant lists live in `setup/course-setup/course.tfvars` and
`participants.csv`. All three stay outside Git. What each script does and
checks: `REFERENCE.md`.

Scripts that handle passwords or invitations run only in the trainer's own
terminal: `entra/invite_guests.sh`, `entra/course_accounts.sh`,
`gitlab/run_accounts.sh`.

## Before you start

- A GitLab instance with an admin account, and two runner VMs from the
  infrastructure code outside this repository: the plan VM with the project
  runner `plan` and only `/etc/gitlab-runner/azure/plan`, the apply VM with
  the project runner `apply` and only `/etc/gitlab-runner/azure/apply`. Both
  runners belong to `iac-template/azure-infra`.
- In GitLab, the project `iac-template/opentofu-pipeline` with the tag
  `v1.0.0`. No active instance runner.
- An Azure CLI profile for the target tenant. All scripts use it:
  `az login --tenant <tenant-id>`.
- `participants.csv` outside the repository: `nn,name,email`, one row each for
  `00` to `12`.
- `cp course.env.example course.env` and fill in every value: subscription,
  tenant, GitLab URL, both VMs, the GitLab group paths and the display names of
  the plan and apply service principals. The scripts read this file; a value
  set in the shell wins.

## 1. Azure: accounts and resources

1. Check the tenant settings for course accounts (`REFERENCE.md`, section
   Entra).
2. Entra accounts. Existing guests and course accounts are reused; this only
   reads: `bash entra/object_ids.sh <participants.csv> <domain>`. Keep the
   `<nn> <objectId>` lines. For the participants it lists as missing, and only
   for them, trainer's terminal with a csv of just their rows:
   `bash entra/invite_guests.sh <missing.csv>`, or for people who cannot be
   invited `bash entra/course_accounts.sh <missing.csv> <domain>`.
3. Course resources (resource groups, roles, budgets), in `course-setup/`:
   `cp example.tfvars course.tfvars` and fill in object IDs and budget
   contact. Load the settings with `set -a; . ../course.env; set +a`, then
   `tofu init`, `tofu plan -var-file course.tfvars`, and after review
   `tofu apply -var-file course.tfvars`. Details: `course-setup/README.md`.
4. `tofu output -json participant_resource_groups > <tmp>/groups.json`.

## 2. GitLab: projects and accounts

1. Projects: `bash gitlab/run_projects.sh 00,01,02,03,04,05,06,07,08,09,10,11,12`.
2. Course project: in a checkout of `azure-infra-course`, write one folder per
   participant and the CI file:
   `python3 lab5/generate_stacks.py --groups <tmp>/groups.json --tag v1.0.0 --repo <checkout>`.
   Commit `labs` and `azure-infra-course` as one commit each, with the GitLab
   administrator as author and committer, set per commit (global git config
   stays as it is):
   `git -c user.name="$COMMIT_AUTHOR_NAME" -c user.email="$COMMIT_AUTHOR_EMAIL" commit -m "<message>"`.
   Push both as admin.
3. Protect `main` of `azure-infra-course`: the same `run_projects.sh` line with
   `--protect-main`. This also enables the runners `plan` and `apply` of
   `iac-template/azure-infra` for the course project.
4. In `azure-infra-course`, Settings > CI/CD > Variables: `TF_VAR_subscription_id`.
5. Accounts, trainer's terminal, at most 5 per run:
   `bash gitlab/run_accounts.sh <participants.csv> 00,01,02,03,04 --expires <YYYY-MM-DD>`,
   then `05,06,07,08,09` and `10,11,12`. Hand over the one-time passwords
   separately from the user names.

## 3. Runners

The course uses the runners `plan` and `apply` of the infrastructure code.
The pipeline component routes jobs by the tags `protected-branch-false` and
`protected-branch-true`.

1. Parallel jobs: `bash runners/set_concurrent.sh` (4 on the plan VM for the
   13 merge request plans, 2 on the apply VM).
2. `bash runners/check_course_runners.sh`. It reads `config.toml` on both VMs
   and the runners in GitLab, and changes nothing.

## 4. Check

1. Base state: cancel the first pipeline on `main`, start a new one (Build >
   Pipelines > Run pipeline), read each plan (only `to add`), then start
   `apply_terraform-<nn>` for each folder.
2. End-to-end run with `00` and the two negative tests (`REFERENCE.md`,
   Course runners, step 4).
3. Load test: `REFERENCE.md`, section Load test.
4. Clean up the run-command folders on both VMs (`REFERENCE.md`, section
   Run-command leftovers).

Teardown: `trainer/runbook.md`, section Abbau.
