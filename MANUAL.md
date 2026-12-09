# Manual setup

The same steps `setup.py` runs, for doing them by hand. Values in `<...>` are yours; secrets never go
into a file, only into environment variables of your shell.

Prerequisites: Azure CLI, OpenTofu, Python 3, git; Owner on the subscription; 8 free Dsv6 vCPUs in the
region with a new GitLab, 4 without. For an existing GitLab: an admin token, root on the server, and a
firewall you can open.

```bash
az login --tenant <tenant-id>
az account set --subscription <subscription-id>
```

## 1. Azure base (`code/azure`)

Copy `code/azure/example.tfvars` to a file outside this folder and fill it in. Without a new GitLab set
`create_gitlab = false` and leave out `dns_label` and `admin_cidrs`.

```bash
cd code/azure
tofu init
tofu plan -var-file=<azure.tfvars> -out=azure.tfplan
tofu apply azure.tfplan
tofu output
```

## 2. GitLab

- New GitLab: wait until `https://<dns-label>.<region>.cloudapp.azure.com/users/sign_in` answers
  (10 to 20 minutes). The initial root password is in `/etc/gitlab/initial_root_password` on the VM for
  24 hours. Sign in as root and create a personal access token with the scope `api`.
- Existing GitLab: allow HTTPS (443) from the output `nat_public_ip` to GitLab.

```bash
export GITLAB_TOKEN=<admin token>   # typed in your shell only
```

## 3. Template projects and runners (`code/gitlab`)

Copy `code/gitlab/config.example.toml` to `config.toml` and set `group`, `gitlab_url` and
`runner_identity = "managed"`. Details: `code/gitlab/README.md`.

```bash
cd code/gitlab
python3 gitlab_setup.py --config config.toml check
python3 gitlab_setup.py --config config.toml apply
python3 gitlab_setup.py --config config.toml runner plan
python3 gitlab_setup.py --config config.toml runner apply
python3 gitlab_setup.py --config config.toml runner ci
python3 gitlab_setup.py --config config.toml verify
```

## 4. OpenTofu state in GitLab

In the template group create two private projects, `infra-base` and `infra-course`, and note their
project IDs. Put this `backend.tf` into `code/azure` (ID of `infra-base`) and into
`code/course-setup/setup/course-setup` (ID of `infra-course`):

```hcl
terraform {
  backend "http" {
    address        = "<gitlab-url>/api/v4/projects/<project-id>/terraform/state/default"
    lock_address   = "<gitlab-url>/api/v4/projects/<project-id>/terraform/state/default/lock"
    unlock_address = "<gitlab-url>/api/v4/projects/<project-id>/terraform/state/default/lock"
    lock_method    = "POST"
    unlock_method  = "DELETE"
    retry_wait_min = 5
    username       = "api"
  }
}
```

```bash
export TF_HTTP_PASSWORD="$GITLAB_TOKEN"
cd code/azure
tofu state list > /tmp/before.txt
tofu init -migrate-state -force-copy
tofu state list | diff /tmp/before.txt -   # no output: nothing lost
rm terraform.tfstate terraform.tfstate.backup
```

## 5. Course

Copy `code/course-setup/setup/course.env.example` to `course.env` in the same folder and fill it in
from `tofu output` of step 1. The course scripts read it.

1. Participants: a CSV `nn,name,email`, `00` is the trainer. Look up each participant's Entra object ID:
   ```bash
   az rest --method get --url "https://graph.microsoft.com/v1.0/users" \
     --url-parameters "\$filter=mail eq '<email>' or userPrincipalName eq '<email>'" "\$select=id"
   ```
   Without an account: `setup/entra/invite_guests.sh` (guests) or `setup/entra/course_accounts.sh`.
2. Resource groups: fill in `setup/course-setup/example.tfvars` (copy outside this folder), then:
   ```bash
   cd code/course-setup/setup/course-setup
   tofu init
   tofu plan -var-file=<course.tfvars> -out=course.tfplan
   tofu apply course.tfplan
   tofu output -json participant_resource_groups > <groups.json>
   ```
3. GitLab projects (new GitLab, by run command on the VM):
   ```bash
   bash code/course-setup/setup/gitlab/run_projects.sh 00,01,02
   ```
   On an existing GitLab render the script and run it on the server as root:
   ```bash
   python3 code/course-setup/setup/gitlab/render.py projects --participants 00,01,02 --out projects.rb
   sudo chown git:git projects.rb && sudo gitlab-rails runner projects.rb
   ```
4. First commits: push the folder `exercises` to `iac-course/labs`. For `iac-course/azure-infra-course`
   copy `code/azure-infra-course`, run
   `python3 code/course-setup/setup/lab5/generate_stacks.py --groups <groups.json> --tag v1.0.0 --repo <copy>`,
   and push the copy.
5. Protect `main`: step 3 again with `--protect-main`.
6. CI/CD variable `TF_VAR_subscription_id` (masked) in `iac-course/azure-infra-course`.
7. Accounts, one of:
   - participants' own GitLab accounts: add them as members: Reporter in `labs` and
     `<template-group>/opentofu-pipeline`, Developer in `azure-infra-course`, Maintainer in their
     `state-<nn>`;
   - course accounts: `bash code/course-setup/setup/gitlab/run_accounts.sh <participants.csv> 00,01,02
     --expires <YYYY-MM-DD>` (prints one-time passwords; on an existing GitLab use `render.py accounts`).

## 6. Runners for the course

```bash
bash code/course-setup/setup/runners/set_concurrent.sh
bash code/course-setup/setup/runners/check_course_runners.sh   # new GitLab only
```

## Remove

In reverse order: accounts or memberships, course groups `iac-course` and `iac-course-internal`,
`tofu destroy` in `code/course-setup/setup/course-setup`, template projects and runners, then move the
state of `code/azure` back (delete `backend.tf`, `tofu init -migrate-state -force-copy` with
`TF_HTTP_PASSWORD` set) and run `tofu destroy` there.
