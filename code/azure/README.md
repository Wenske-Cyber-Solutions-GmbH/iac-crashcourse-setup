# GitLab on Azure

Self-managed GitLab EE on one VM plus two runners (plan: Reader, apply:
Owner, protected), each with its own managed identity, roles only on
the lab resource group.

Diagram: [azure-setup](../../docs/diagrams/azure-setup.drawio.png)

Throwaway environment. No secrets go into this code, its variables or its
state: the root password and the runner tokens are handled by hand below.

## 1. Prerequisites

Azure CLI signed in to the sandbox tenant, sandbox subscription selected:

```bash
az account show --query "{name:name, id:id}" --output table
```

Register the resource providers once (Terraform does not do it, so a plan
never changes the subscription):

```bash
az provider register --namespace Microsoft.Compute --wait
```

```bash
az provider register --namespace Microsoft.DevTestLab --wait
```

Check the vCPU quota: the stack needs 8 vCPU in the Dsv6 family (Sweden
Central; Germany West Central is restricted for the sandbox subscription).
Dsv6 sizes are NVMe-only, which the code already sets.

```bash
az vm list-usage --location swedencentral --query "[?name.value=='StandardDsv6Family' || name.value=='cores'].{name:name.value, current:currentValue, limit:limit}" --output table
```

## 2. Configure

Copy `example.tfvars` to `terraform.tfvars` (git-ignored) and fill it in:

- `admin_cidrs`: your public egress IP as `/32`. Only these ranges reach
  GitLab on 443 and 22.
- `ssh_public_key`: an OpenSSH public key (never the private key).
- `dns_label`: must be free in the region; GitLab becomes
  `https://<dns_label>.swedencentral.cloudapp.azure.com`.
- `budget_amount`, `budget_contact_emails`: required. The sandbox has no
  spending limit; alerts go out at 80 % and 100 % per resource group.

`gitlab_version`, `runner_version`, `dns_label` and `ssh_public_key` only
take effect when a VM is created. Changing them later does not replace the
VMs (that would lose GitLab's secrets and the runner registrations); see
section 7 for upgrades.

## 3. Deploy

```bash
terraform init
```

```bash
terraform plan -out tfplan
```

Review the plan, then:

```bash
terraform apply tfplan
```

GitLab installs in the background after `apply` (cloud-init). Progress:

```bash
az vm run-command invoke --resource-group <main_resource_group_name> --name <gitlab_vm_name> --command-id RunShellScript --scripts "cloud-init status; df -h /var/opt/gitlab; tail -n 20 /var/log/cloud-init-output.log"
```

Done when `cloud-init status` says `done` and `/var/opt/gitlab` is on the
data disk.

## 4. First sign-in

```bash
az vm run-command invoke --resource-group <main_resource_group_name> --name <gitlab_vm_name> --command-id RunShellScript --scripts "cat /etc/gitlab/initial_root_password"
```

Sign in at `gitlab_url` as `root`, change the password at once (GitLab
deletes the file after 24 hours). Do not paste the password anywhere.

## 5. Runners and GitLab settings

Runners, groups, projects and settings are set up by `code/gitlab`. Follow its README.

## 6. Runner service principals

Besides the managed identities, the stack can create two service principals
(Entra app registrations `sp-<project>-<environment>-plan` and `-apply`) that
sign in with a certificate: `plan` has Reader, `apply` Owner, both only
on the lab resource group. They are created only when `runner_sp_certificates`
in `terraform.tfvars` holds a certificate for the role; the default `{}`
creates nothing.

- Only the public certificate (PEM) goes into `terraform.tfvars`. Terraform
  rejects values containing a private key.
- The private keys are created on the runner VM and stay there, as
  `/etc/gitlab-runner/azure/<key>/client.pfx` (`plan` and `apply`). They never
  appear in this code, the variables or the state.
- The signed-in user needs the right to create applications in the tenant
  (Application Developer role, or "Users can register applications" enabled).
- The client IDs are in the output `runner_sp_client_ids`.

## 7. Daily use

All VMs stop every evening (`shutdown_time`, default 20:00). Start them:

```bash
az vm start --resource-group <main_resource_group_name> --name <vm name>
```

Stop them by hand:

```bash
az vm deallocate --resource-group <main_resource_group_name> --name <vm name>
```

Your IP changed and GitLab no longer answers: update `admin_cidrs` in
`terraform.tfvars`, then plan and apply. Run-command works regardless.

Upgrades happen on the running VM, not through Terraform. Follow GitLab's
upgrade path (required stops) when jumping versions:

```bash
az vm run-command invoke --resource-group <main_resource_group_name> --name <gitlab_vm_name> --command-id RunShellScript --scripts "apt-get -o DPkg::Lock::Timeout=600 update && DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=600 install -y gitlab-ee=<new version>"
```

For runners the same with `gitlab-runner=<version> gitlab-runner-helper-images=<version>`.
Then set the new version in `variables.tf` too, so a rebuilt environment
matches. A new SSH key goes onto a running VM with
`az vm user update --resource-group <rg> --name <vm> --username azureuser --ssh-key-value <path to .pub>`.

## 8. Tests

`tests/*.tftest.hcl` run as plans against the sandbox and create nothing.
They need a var-file outside the repo with `subscription_id`, `admin_cidrs`,
`ssh_public_key`, `budget_amount`, `budget_contact_emails` and a `dns_label`
different from the real one:

```bash
terraform test -var-file=<path to test.tfvars>
```

`tests/integration/` deploys the whole stack, checks the values Azure
assigns, and destroys it again:

```bash
terraform test -test-directory=tests/integration -var-file=<path to test.tfvars>
```

Static checks:

```bash
terraform fmt -check -recursive
```

```bash
terraform validate
```

```bash
checkov -d . --framework terraform --quiet --compact --skip-path .terraform
```

## 9. Teardown

```bash
terraform destroy
```

If the state file is lost, delete both resource groups:

```bash
az group delete --name <main_resource_group_name>
```

```bash
az group delete --name <lab_resource_group_name>
```

## Troubleshooting

- **DNS label taken:** apply fails at the public IP. Choose another
  `dns_label`.
- **Install failed:** `cloud-init status` shows `error`. The cause is in
  `/var/log/cloud-init-output.log`. After fixing it, re-run the install
  script via run-command; it is safe to run again and also finishes the
  steps after a failed one (for example disabling sign-up):
  `/usr/local/sbin/install-gitlab.sh` on the GitLab VM,
  `/usr/local/sbin/install-runner.sh` on a runner.
- **Let's Encrypt failed:** check that rule `http-acme` (port 80) exists,
  then re-run `/usr/local/sbin/install-gitlab.sh` as above.
- **Data disk not mounted:** `df -h /var/opt/gitlab` shows the OS disk; check
  `/var/log/cloud-init-output.log` for `data disk LUN 0 not found`.
