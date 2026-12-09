# IaC course setup

One command sets up the IaC crash course environment in an Azure tenant:

- two GitLab runners in Azure, each on its own VM (plan: Reader, apply: Owner), and either a new GitLab server in Azure or the connection to an existing GitLab,
- the GitLab template projects: the pipeline component `opentofu-pipeline` and `azure-infra`,
- if wanted, the course: one resource group per participant, the course projects with one OpenTofu folder per participant, and the participants' access. Participants use their own Entra ID accounts; in GitLab either their own accounts or new course accounts.

## What you need

- macOS or Linux with Python 3.11 or later, Azure CLI, OpenTofu and Git. The command checks them.
- Owner on the target subscription.
- For the course: participants' e-mail addresses that match their Entra ID accounts. Only for someone without an account, the right to invite guests or create users.
- 8 free vCPUs of the Dsv6 family in the chosen region (4 with an existing GitLab). The command checks this too.
- With an existing GitLab: an admin account, root access to the server for the course part, and a firewall you can open for the runners' address.

## Run

Copy this folder to a local disk first and run it there, not in a synced folder (SharePoint, OneDrive): the setup writes one-time passwords and, until GitLab exists, the OpenTofu state into it.

```bash
python3 setup.py
```

It asks one question at a time; Enter keeps the value in brackets. Before every change in Azure or GitLab it shows what it will do and waits for a yes. If it stops, run the same command again: it continues where it stopped.

## What stays in this folder

- `.setup/`: your answers and the generated settings. `.setup/handover/` holds the one-time passwords of new accounts; delete the files once you have handed them over. Never commit `.setup/`.
- The OpenTofu state is in GitLab, one private project per stack in the template group (`infra-base`, `infra-course`); `backend.tf` in each stack holds its address, the token comes from `TF_HTTP_PASSWORD`. Only until GitLab exists, the state of `code/azure` is a local file here.

## Folders

- `code/azure`: VMs, network, identities, budgets
- `code/gitlab`: sets up the template projects and registers the runners
- `code/opentofu-pipeline`, `code/azure-infra`: content of the template projects
- `code/azure-infra-course`, `code/course-setup`: course project content and course scripts
- `exercises`: the participant exercises, pushed to `iac-course/labs`

## Remove

```bash
python3 setup.py remove
```

It lists the parts (course accounts, course projects, participant resource groups, template projects and runners, Azure resources) and removes the ones you pick, or everything, in the right order. Participants' own accounts in Entra ID and GitLab are never deleted; only what the setup created or granted is removed. Run `python3 setup.py` afterwards to set a part up again. On an existing GitLab with delayed deletion, top-level groups are only marked for deletion; GitLab removes them after its waiting period, and the names are free again right away.
