# course-setup

Trainer stack for the IaC crash course. It creates, in the course sandbox subscription:

- one resource group `rg-course-<nn>` per participant (`00` is the trainer's test participant),
- Reader for the plan runner service principal and Owner for the apply runner service principal (so pipelines can also manage role assignments, locks and policies), on each participant group only,
- Contributor for each participant's own Entra object, on their own group only,
- one budget per group plus one subscription budget over all groups.

No role is assigned at subscription scope and no Entra user is created. The service principals are looked up by display name (`TF_VAR_plan_sp_display_name`, `TF_VAR_apply_sp_display_name` in `setup/course.env`).

State stays local and is git-ignored, as are all `*.tfvars` except `example.tfvars`.

## Apply order

1. Register the resource providers once by hand (the stack never does): `Microsoft.Network`, `Microsoft.Storage`; `Microsoft.CloudShell` only if the Cloud Shell fallback is used.
2. Collect the participants' Entra object IDs (accounts are created outside this stack).
3. `cp example.tfvars course.tfvars`, fill in the placeholders. Load the settings: `set -a; . ../course.env; set +a`.
4. Sign in with the separate sandbox profile, then `tofu init`, `tofu plan -var-file course.tfvars`, and after review `tofu apply -var-file course.tfvars`.
5. `tofu output -json participant_resource_groups` feeds the later course steps.

## Teardown order

1. Participants destroy their own labs (`tofu destroy` in their lab folders).
2. List what remains, into a private temporary directory (the listings contain resource IDs with the subscription ID and are never committed): `leftovers="$(mktemp -d)"` (mode 0700, not a world-readable `/tmp` folder), for each group run `az resource list --resource-group <group> --output json > "$leftovers/<group>.json"`, then `python3 ../list_leftovers.py "$leftovers"/rg-course-*.json`. Exit code 1 lists the leftovers; clear them or accept that they will be deleted. Delete the directory afterwards (`rm -rf "$leftovers"`).
3. `tofu destroy -var-file course.tfvars -var allow_destroy_with_contents=true`. Pass the flag on this command only and never store it in `course.tfvars`, otherwise a later apply would carry `true`. With the default `false`, a destroy first deletes role assignments and budgets and then fails on groups that still contain resources: safe, but the trainer has to clean up and run it again.
4. Remove the participant accounts and invitations.
5. Delete what stays on the trainer's laptop: the local state of this stack (`terraform.tfstate`, `terraform.tfstate.backup`), `course.tfvars` (object IDs, contact e-mail) and the `participant_resource_groups` JSON used for the Lab 6 generator. They are git-ignored, not gone.

## Tests

Mocked only, nothing touches Azure:

```text
tofu init -backend=false
tofu test
python3 -m unittest discover -s tests -v   # from the repository root
```
