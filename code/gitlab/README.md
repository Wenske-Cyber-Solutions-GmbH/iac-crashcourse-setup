# GitLab setup

Diagram: [gitlab-setup](../../docs/diagrams/gitlab-setup.drawio.png)

Sets up the GitLab side of the test environment from one config file:

- the group with the private projects `opentofu-pipeline` (one commit, tag `v1.0.0`) and `azure-infra` (one commit),
- their settings, the protected branch `main` and the protected tags (sections 3 and 4 of the `azure-infra` runbook),
- the CI/CD variables `TF_VAR_subscription_id` and `TF_VAR_resource_group_name`,
- the runners `plan`, `apply` and `ci` (section 8 of the runbook; by default as in section 11, with the managed identities of the runner VMs).

Host, tenant, subscription, resource groups, VM names and client IDs are not stored here. The script reads them from `az account show` and from the outputs of `code/azure`. `config.toml` can override each of them. Set no `ARM_*` variables at instance level.

## Before you start

- `code/azure` is deployed, and `terraform output` works in that folder.
- The Azure CLI is signed in to the target tenant and subscription: `az login --tenant <tenant id>`, then `az account set --subscription <subscription id>`.
- Python 3.11 or later, and git. The commits carry the name and public email of the token owner (or its commit email), or `commit_author_name` and `commit_author_email` from `config.toml`.
- You can sign in to GitLab as an administrator (`code/azure` README, section 4).

## Steps

1. In GitLab, as the administrator, create a personal access token with the scopes `api` and `create_runner` (plus `admin_mode` if Admin Mode is on) and an expiry date of tomorrow.
2. Copy `config.example.toml` to `config.toml` and check `group`.
3. Run `python3 gitlab_setup.py check`. It shows the group, the identity mode and the VM of each runner, and calls nothing in GitLab.
4. Read the token without echo, one line at a time:

   ```
   read -rs GITLAB_TOKEN
   export GITLAB_TOKEN
   ```

5. Run `python3 gitlab_setup.py apply`.
6. Run `python3 gitlab_setup.py runner plan`, then `runner apply`, then `runner ci`. Each creates the runner in GitLab and registers it on its VM through a managed run command. The runner token goes from GitLab to the VM without being shown.
7. Run `python3 gitlab_setup.py verify`. It should end with `0 differ`.
8. Run `unset GITLAB_TOKEN` and revoke the token in GitLab.

You should now see the pipelines of `opentofu-pipeline` for `main` and `v1.0.0` pass, and the first `main` pipeline of `azure-infra` run up to the manual `apply_terraform`. Do not start it; the first apply comes from a merge request (runbook section 9).

## Running it again

`apply` creates what is missing and sets settings, protections and variables back to the baseline. It pushes only into empty projects. It stops at a protected branch, protected tag or variable outside the baseline instead of deleting it. `runner` refuses a runner that already exists: delete it in GitLab and run `gitlab-runner unregister --name <runner>` on its VM first.

## Change the author of the first commits

`python3 gitlab_setup.py reauthor` rebuilds the single commit of both projects with the commit author above, with the same files, message and date, and creates tag `v1.0.0` again on the new commit. It first checks that each project still has exactly one commit, only the branch `main` and no other tag, and stops otherwise. It allows force push on `main` only for its own push and restores the protection afterwards, also when the push fails. A second run changes nothing. Run `verify` afterwards.

## Certificate mode

With `runner_identity = "certificate"`, `plan` and `apply` sign in with the service principals of `runner_sp_certificates` (`code/azure` README, section 6). Set it in `config.toml`, then, before the second apply of `code/azure`:

```
python3 gitlab_setup.py cert plan
python3 gitlab_setup.py cert apply
```

Each creates `/etc/gitlab-runner/azure/<key>/client.pfx` on the VM of its runner, as in runbook section 7, and prints the public certificate as an entry for `runner_sp_certificates` plus its SHA-1 thumbprint. The private key stays on the VM. A second run keeps the file and prints the same certificate; replacing it is a rotation (runbook section 12). Put both entries into `runner_sp_certificates = { ... }` in `code/azure`, apply there, then check that each app registration holds exactly the certificate with the thumbprint of its key.

For one runner host as in runbook section 6, set `apply` under `[runner_vms]` to the plan VM.

## Not covered

- The administrator's first sign-in and the token of step 1.
- Members and their roles (runbook section 4, items 9 and 10).
- The course groups, projects and accounts. They come from the course setup.

## Tests

```
python3 -m unittest discover -s tests
```

They run against an in-memory GitLab and a stubbed `gitlab-runner` and change nothing. With PyYAML installed, they also run the tests of the exported `opentofu-pipeline`.
