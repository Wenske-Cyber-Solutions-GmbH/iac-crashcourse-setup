# Changelog

## v1.0.0

First release of the component `validate-plan-apply`.

- One include per root module. Inputs: `tf_root` (one folder name, the job name suffix and the state name), `tf_implementation` (`tofu` or `terraform`), `tf_version` (`1.13.10` or `1.17.2`), `use_terragrunt` (only `false`), `apply_when`, `image`, `tflint_version`, `tflint_sha256`, `checkov_image`.
- Jobs `<action>_<root>`: `fmt`, `validate`, `tflint`, `checkov`, `plan`, `show`, `checkov_plan` in merge requests; `fmt`, `validate`, `plan`, `show`, `checkov_plan`, `apply` (manual) and `force_release_lock` (manual) on the default branch.
- Runner tags: `protected-branch-$CI_COMMIT_REF_PROTECTED` routes the jobs to the plan runner (`protected-branch-false`) in merge requests and to the apply runner (`protected-branch-true`) on the protected default branch. `apply` and `force_release_lock` always use `protected-branch-true`.
- The project defines `workflow` and `stages` (`validate`, `plan`, `review`, `apply`, `cleanup`); the component holds jobs only.
- Terraform and OpenTofu binaries are checked against a SHA-256 the component carries; other versions are refused. Images are pinned by tag and digest.
- Merge request plans take no state lock; default branch plans do. The apply runs the saved plan of its pipeline with the provider lock file of the plan.
- Native tests run only in merge request pipelines, on the read-only plan runner.
- Plan artifacts are for Developers and above and expire after one day. Plan, apply and lock release of a root module share the resource group `tf-<root>`.
- Minimum GitLab version 17.1.
