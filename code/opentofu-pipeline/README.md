# opentofu-pipeline

A GitLab CI/CD component for Terraform and OpenTofu projects that deploy to Azure. The component `validate-plan-apply` is included once per root module. It checks the format, validates, lints, plans and applies the root module, and it offers a manual job that releases a stuck state lock.

Minimum GitLab version: 17.1.

## How it works

Each root module is one folder at the top of the repository, for example `terraform`. Shared code lives in `modules/`. Each root module has its own GitLab-managed state, named like the folder.

Merge request pipeline, on the plan runner:

1. `fmt_<root>` checks the format of the root module and of `modules/`.
2. `validate_<root>` runs `init -backend=false`, `validate` and, if the root module has a `tests/` folder, the native tests.
3. `tflint_<root>` and `checkov_<root>` scan the code.
4. `plan_<root>` plans without taking the state lock. The counts show in the merge request on the `Reports` tab under `Terraform`.
5. `show_<root>` prints the plan. `checkov_plan_<root>` scans it.

Default branch pipeline, on the apply runner:

1. `fmt_<root>` and `validate_<root>`, then `plan_<root>` with the state lock.
2. `show_<root>` and `checkov_plan_<root>`.
3. `apply_<root>` applies the saved plan of the same pipeline. It starts manually.
4. `force_release_lock_<root>` is a manual job that releases a stuck state lock.

`<root>` is the value of `tf_root`. With `tf_root: 'terraform'` the jobs are called `fmt_terraform`, `plan_terraform` and so on.

A job is created only if the merge request or commit changes `<root>/`, `modules/`, `.gitlab-ci.yml`, `.tflint.hcl` or `.checkov.yaml`. In merge requests `fmt_<root>` always runs, so a merge request that only changes a README still gets a pipeline that can pass.

A pipeline runs with the rights of the user who starts it: a push, a rebase, an applied suggestion or a re-run. A Maintainer who re-runs someone else's merge request runs that author's code with Maintainer rights on the state. Review the CI configuration and the tests of a merge request before you push to it or re-run it. Before you start `apply_<root>`, read the line "Plan: x to add, y to change, z to destroy" in `show_<root>`. Every destroy needs a reason.

## Include

The project's `.gitlab-ci.yml` defines `workflow` and `stages` and includes the component:

```yaml
---
workflow:
  rules:
    - when: always

stages:
  - validate
  - plan
  - review
  - apply
  - cleanup

include:
  - component: $CI_SERVER_FQDN/<group>/opentofu-pipeline/validate-plan-apply@v1.0.0
    inputs:
      tf_root: 'terraform'
      tf_implementation: tofu
      tf_version: 1.13.10
      use_terragrunt: false
```

Replace `<group>` with the group that holds this project. Always include an exact tag, never a branch. For several root modules, add one include per root module, each with its own `tf_root`.

- All five stages must exist, or pipeline creation fails. `cleanup` holds no job yet.
- `workflow: rules: - when: always` causes no duplicate pipelines: every job matches merge request pipelines or the default branch and nothing else, so branch and tag pipelines have no jobs and GitLab does not create them.
- The jobs ignore the `default:` section of `.gitlab-ci.yml`. Each job sets its own image and tags.
- Plan, apply and lock release of a root module share the resource group `tf-<root>` and cannot be cancelled automatically. A cancelled plan or apply can leave the state locked.

## Inputs

| Input | Default | Meaning |
|---|---|---|
| `tf_root` | required | Folder of the root module at the top of the repository: lower-case letters, digits, `-` and `_`, at most 63 characters, no slash. It is the job name suffix and the state name, so it must be unique per project. |
| `tf_implementation` | required | `tofu` or `terraform`. |
| `tf_version` | required | `1.13.10` for OpenTofu, `1.17.2` for Terraform. Other combinations fail before the download. |
| `use_terragrunt` | `false` | Only `false` is supported. With `true`, `fmt_<root>` fails and the pipeline stops before the plan. |
| `apply_when` | `manual` | `manual` or `on_success`. Keep `manual`. |
| `image` | `alpine:3.22@sha256:4934…898f` | Base image for the Terraform or OpenTofu jobs and tflint. |
| `tflint_version` | `0.66.0` | tflint release. |
| `tflint_sha256` | `22be…1e2e` | SHA-256 of `tflint_linux_amd64.zip`. |
| `checkov_image` | `bridgecrew/checkov:3.4.11@sha256:68da…2566` | Image of the two Checkov jobs. |

The full defaults are in `templates/validate-plan-apply.yml`. Terraform 1.6 and later is licensed under the Business Source License 1.1, OpenTofu under the Mozilla Public License 2.0. Check that your use of Terraform fits its license.

## Runners

| Runner | Tag | Protected | Azure identity |
|---|---|---|---|
| plan runner | `protected-branch-false` | no | read-only (Reader) |
| apply runner | `protected-branch-true` | yes | write (Owner) |
| ci runner | `ci-lint` | no | none; runs the tests of this component project |

The jobs tagged `protected-branch-$CI_COMMIT_REF_PROTECTED` go to the plan runner in merge request pipelines and to the apply runner on the protected default branch. Any other value matches no runner, so the job waits instead of running on the wrong side. `apply_<root>` and `force_release_lock_<root>` always carry `protected-branch-true`: their job token can write the state.

Rules that keep this separation:

- Protect only the default branch and no tags. A merge request from another protected branch would run on the apply runner. Leave the setting "Allow merge request pipelines to access protected variables and runners" off.
- Both Azure runners are project runners, enabled only for the infrastructure projects. Never use instance or group runners for these tags.
- Every merge request job can read the plan runner's identity, so anyone who can open a merge request can use it outside GitLab. This is accepted because it is read-only. Keep it read-only.
- Azure credentials come only from the runner configuration, never from the repository, CI/CD variables, job logs or plan artifacts.

The runners need network access to GitLab itself, the image registries (Docker Hub or your mirror, `registry.gitlab.com` for the helper image), the Alpine package mirrors, GitHub (OpenTofu and tflint releases, `api.github.com` for `tflint --init`, git for registry modules), the provider registry (`registry.opentofu.org`, or `registry.terraform.io` and `releases.hashicorp.com` for Terraform), and Azure Resource Manager and Entra ID. The ci runner also needs PyPI (`pypi.org`, `files.pythonhosted.org`). This list has not been checked against a real proxy.

## Files the project must have

- `.tflint.hcl` and `.checkov.yaml` at the repository root.
- An empty `backend "http" {}` block in each root module. The jobs set address, lock and credentials.

## Who can see the plan

The plan files hold every input and attribute in clear text, values marked as sensitive included. Secrets must never be root module inputs or CI/CD variables.

- The plan artifacts are for Developers and above and expire after one day. Turn off "Keep artifacts from most recent successful jobs" (Settings, CI/CD, Artifacts), or they outlive the day.
- `show_<root>` prints the plan into the job log, and every member who can read job logs sees it. Keep the project private, give the Reporter role to nobody who may not see the plan, and turn off "Public pipelines" (Settings, CI/CD, General pipelines).

## Native tests

The native tests run only in merge request pipelines, on the read-only plan runner. A test with `command = apply` would otherwise create resources from the apply runner, outside the reviewed plan. On the plan runner such a test fails with an authorization error. Write tests with `command = plan` or with mocked providers.

## Releasing a stuck state lock

A cancelled plan or apply can leave the state locked. The next plan then fails with "Error acquiring the state lock".

1. Make sure no plan or apply of this root module runs and nobody works on the state outside the pipeline.
2. In the latest default branch pipeline, start `force_release_lock_<root>` (or run a new pipeline on the default branch first).
3. Confirm the warning. The job deletes the lock through the GitLab state API.
4. Retry the failed plan.

The job waits while a plan or apply of the same root module runs. The API call needs the Maintainer role.

## Pinned versions

Images are pinned by tag and digest. The binaries are checked with `sha256sum -c` before they are installed. Providers are pinned per pipeline: the default branch plan writes `.terraform.lock.hcl` and the apply uses exactly that file. `apk` packages, the tflint ruleset and registry modules are not pinned by checksum.

| Binary | Version | SHA-256 of the linux amd64 zip | Source |
|---|---|---|---|
| OpenTofu | 1.13.10 | `c1f0d6b34d8328f963d3b1ad10896fae30a6c6890596190ffef477dab991090f` | `SHA256SUMS` of the GitHub release |
| Terraform | 1.17.2 | `e6f16b2f0b137ee5729caa8c4e79a3bae4ee261acd198a1fcfa8584a6296605b` | `SHA256SUMS` on `releases.hashicorp.com`, matched against the zip and HashiCorp's Homebrew tap |

The GPG signature of the Terraform `SHA256SUMS` has not been checked yet.

To add a version: check the signature of the release's `SHA256SUMS`, add the version to the `options` of `tf_version`, add a branch with URL and checksum to the `case` block in `templates/validate-plan-apply.yml`, extend the tests, add a line to `CHANGELOG.md` and release a new tag. To update an image, take the digest of the multi-arch index from the registry; for tflint, take the SHA-256 from the release's `checksums.txt`.

## Releases

A release is a protected tag `vX.Y.Z` on the default branch (protect `v*` for Maintainers). Projects include an exact tag, so a change reaches a project only when its owner changes the tag.

A Maintainer of this project can delete a tag and create it again on another commit, and so controls what runs with the apply identity. Keep the Maintainers of this project the same as those of the infrastructure projects, protect the default branch and tag only reviewed commits. To rule this out, include the full commit SHA instead of the tag.

Describe every release in `CHANGELOG.md`.

## Tests of this project

```
pip install PyYAML==6.0.4
python -m unittest discover -s tests -v
```

The tests render the template approximately the way GitLab does and run the generated shell lines with `sh`. GitLab's CI Lint is the real check. The project's `.gitlab-ci.yml` runs the tests on the ci runner.
