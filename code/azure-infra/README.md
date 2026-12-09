# azure-infra

Infrastructure project for Azure. It holds OpenTofu code and a GitLab pipeline that checks, plans and applies it. The pipeline lives in a second project, `opentofu-pipeline`, and is included here by exact version tag.

```
.gitlab-ci.yml      workflow, stages and the include of the pipeline
.tflint.hcl         tflint configuration
.checkov.yaml       Checkov configuration
terraform/          the code: virtual network, subnet and network security group
modules/            child modules shared by root modules (empty at first)
```

This README is also the setup guide. On the setup day, work through sections 2 to 10 in order. Each step ends with what you should see before you go on. Section 11 replaces sections 7 and 8 if the runners run in Azure with managed identities. The inputs and network needs of the pipeline are in the README of `opentofu-pipeline`.

## 1. How it works

`terraform/` is a root module with its own state. Merge requests plan on a runner whose Azure identity can only read. Only the protected `main` branch reaches a second runner with a write identity.

The `.gitlab-ci.yml` holds `workflow`, `stages` and one include of the component `validate-plan-apply`. All jobs come from the component. Keep all five stages. GitLab creates a pipeline for every push and merge request, but every job matches merge request pipelines or `main` only, so a push to a branch with an open merge request runs the jobs once.

Each job name ends with the folder of the root module, for example `plan_terraform`.

Merge request pipeline (all jobs on the `plan` runner, tag `protected-branch-false`):

1. `fmt_terraform` checks the format of `terraform/` and `modules/`. It runs in every merge request.
2. `validate_terraform` runs `tofu init -backend=false` and `tofu validate`, and `tofu test` for the tests in `terraform/tests/`.
3. `tflint_terraform` and `checkov_terraform` scan the code.
4. `plan_terraform` plans against the real state with `-lock=false` (it never writes state). The counts of the plan show in the merge request on the `Reports` tab under `Terraform`.
5. In the `review` stage, `show_terraform` prints the plan and `checkov_plan_terraform` scans it.

Pipeline on `main` (all jobs on the `apply` runner, tag `protected-branch-true`):

1. `fmt_terraform` and `validate_terraform`, then `plan_terraform` (takes the state lock, saves the plan) in the `plan` stage, then `show_terraform` and `checkov_plan_terraform` in the `review` stage.
2. `apply_terraform` (stage `apply`) applies exactly that saved plan. It starts manually. If the state changed in the meantime, OpenTofu rejects the old plan. This usually means a newer pipeline already applied. Do not retry the plan or the apply in the older pipeline: it plans the old commit and can deploy a revert. Start a new pipeline on `main` (Build > Pipelines > Run pipeline) and apply only from the newest `main` pipeline. An older pipeline whose plan is not stale can still be applied, so check the pipeline before you start the apply.

The jobs run only if the merge request or commit changes `terraform/`, `modules/`, `.gitlab-ci.yml`, `.tflint.hcl` or `.checkov.yaml`. Only `fmt_terraform` runs in every merge request, so a merge request that changes only a README still gets a pipeline that can pass. Scheduled, web-triggered or API pipelines on `main` always plan.

Plan files hold every input and attribute in clear text, including values marked as sensitive. The plan artifacts are visible only to Developers and above and expire after one day. `show_terraform` prints the plan into the job log, which every member with the Reporter role or above can read (section 4). See section 13 for secrets.

A pipeline runs with the rights of the user who starts it (a push, a rebase, an applied suggestion or a re-run). The job token has that user's access level on the state. When a Maintainer starts a pipeline on a Developer's merge request, the Developer's CI configuration runs with Maintainer rights on the state. Before you push to, rebase or re-run someone else's merge request, review its CI configuration and its tests. Before you start `apply_terraform`, read the line "Plan: x to add, y to change, z to destroy" in the log of `show_terraform` of the same pipeline. Every destroy needs a reason. Keep `apply_when: manual` while this holds.

Who can do what (GitLab Free):

| Action | Role |
|---|---|
| Open a merge request, see the checks and the plan | Developer |
| Merge to `main` | Maintainer |
| Start the manual apply on `main` | Whoever may merge to `main`, so Maintainer |
| Change the pipeline component or tag a release | Maintainer of the `opentofu-pipeline` project |

On Free, GitLab does not enforce an approval count. The second pair of eyes is the Maintainer who merges. Section 4 lists the Premium add-on.

A stuck state lock (for example after a cancelled job) is released with the manual job `force_release_lock_terraform` in a `main` pipeline. It asks for confirmation and runs on the `apply` runner. Start it only when no plan or apply is running and nobody works on the state outside the pipeline. The README of `opentofu-pipeline` describes it ("Releasing a stuck state lock").

## 2. Before you start

You need:

- GitLab 17.1 or later.
- A group for both projects, and the Owner role in it.
- A second account with the Developer role, for the checks in sections 9 and 10.
- A Linux host for the runners as described in section 6 (option A), or two virtual machines in Azure (option B, section 11).
- Outbound HTTPS from the runner host to the hosts listed in the README of `opentofu-pipeline` ("Runners and tags"), directly or through a proxy.
- Someone who can create app registrations and role assignments in your tenant (section 5), and someone with root on the runner host.
- A workstation with Git that reaches your GitLab. If the workstation reaches the internet through Microsoft Global Secure Access, its traffic leaves from shared Microsoft addresses that change and that every Global Secure Access customer uses. An IP allowlist on the GitLab host that names one address then breaks, and allowing those ranges opens GitLab to every tenant that uses the service. Use a bypass rule for the GitLab host name or Entra Private Access instead.

Have these values at hand. None of them is a secret:

| Value | Used in |
|---|---|
| GitLab URL and the full path of the group | sections 3 and 8 |
| Tenant ID | sections 5 and 8 |
| Client ID of the `plan` and of the `apply` app registration | sections 5 and 8 |
| Subscription ID and an existing resource group for `terraform/` | sections 4 and 5 |

You should now have every value in the table. If one is missing, sort it out first: the steps after section 4 depend on them.

## 3. Put both projects into your GitLab

Push each project into a new, empty project. We recommend this over GitLab's project export and import, for two reasons. An export file imports only into the same or a later GitLab version, so an export from a newer instance does not import into an older one. And an export brings along merge requests and pipeline history that belong to the old instance.

You get each project as a folder. If you got them as Git repositories with history instead, skip `git init`, `git add`, `git commit` and `git tag` below and only add the remote and push.

1. In the group, create two blank projects named `opentofu-pipeline` and `azure-infra` (New project > Create blank project). Choose Private, untick "Initialize repository with a README" so the repository stays empty, and click "Create project".

   You should now see two empty projects in the group.

2. Push `opentofu-pipeline` with its release tag, from the folder of that project:

   ```
   git init -b main
   git add .
   git commit -m "Add pipeline component v1.0.0"
   git tag -a v1.0.0 -m "v1.0.0"
   git remote add origin https://<GitLab host>/<group>/opentofu-pipeline.git
   git push -u origin main
   git push origin v1.0.0
   ```

   You should now see the tag `v1.0.0` under Code > Tags, and pipelines for `main` and `v1.0.0` under Build > Pipelines. Their `test` job stays pending until a runner with the tag `ci-lint` exists (section 8).

3. In the folder of `azure-infra`, open `.gitlab-ci.yml` and replace `<group>` with the full path of the group, for example `infrastructure` or `it/infrastructure`. Then push it the same way, without a tag:

   ```
   git init -b main
   git add .
   git commit -m "Add azure-infra"
   git remote add origin https://<GitLab host>/<group>/azure-infra.git
   git push -u origin main
   ```

   You should now see a pipeline for `main` under Build > Pipelines with the jobs `fmt_terraform`, `validate_terraform`, `plan_terraform`, `force_release_lock_terraform`, `show_terraform`, `checkov_plan_terraform` and `apply_terraform`. The first jobs stay pending until the runners exist; the later ones wait. If GitLab shows an error about the component instead, the group path in the include is wrong.

Leave this first pipeline alone. When the runners exist (section 8), it runs and shows that the apply runner can sign in. Do not start its `apply_terraform` or `force_release_lock_terraform`. The first apply comes from the first merge request (section 9).

## 4. GitLab settings

These settings are not part of the code. Set them by hand.

In the `azure-infra` project:

1. Settings > Repository > Protected branches. GitLab usually protects `main` when the project is created. Set "Allowed to merge" to Maintainers and "Allowed to push and merge" to No one. GitLab saves the change at once. Protect no other branch and no tag in this project. A protected runner takes jobs from every protected branch and every protected tag, so each one would reach the apply identity. Check the default branch protection of the group for the same reason.
2. Settings > CI/CD > Variables: untick "Allow merge request pipelines to access protected variables and runners" and click "Save changes" below it (GitLab 18.1 and later). In new projects on GitLab 19.6 it is ticked. While it is ticked and source and target branch are protected, merge request pipelines can reach the protected runner.
3. Settings > Merge requests, under "Merge checks": tick "Pipelines must succeed" and "All threads must be resolved", leave "Skipped pipelines are considered successful" unticked, and click "Save changes".
4. Settings > CI/CD > Runners: on the tab "Instance", switch off "Turn on instance runners for this project". On the tab "Group", switch off "Turn on group runners for this project". The plan and apply runners must be project runners, and no other runner may take their tags.
5. Settings > CI/CD > Artifacts: switch off "Keep artifacts from most recent successful jobs". While it is on, the latest plan artifacts outlive their one-day expiry.
6. Settings > CI/CD > Variables > Add variable, once for each variable of `terraform/`: `TF_VAR_subscription_id` (subscription GUID) and `TF_VAR_resource_group_name` (the existing resource group). Neither is a secret. "Masked" keeps the subscription ID out of the job logs; for the resource group choose "Visible". Untick "Protect variable", which is ticked by default, because merge request pipelines run on unprotected branches and would not receive protected variables.
7. In the same place, set "Minimum role to use pipeline variables" to "No one allowed" and click "Save changes" (GitLab 17.1 and later). Create no pipeline trigger tokens.
8. Settings > CI/CD > General pipelines: untick "Public pipelines" and click "Save changes". It is ticked by default.
9. Members who open merge requests need at least the Reporter role in the `opentofu-pipeline` project, so the include resolves. Members of the group have it already.
10. Give the Reporter role in `azure-infra` only to people who may see the plan. Every Reporter can read the job logs, and `show_terraform` prints the plan there.

No Azure credentials (`ARM_*` or others) go into CI/CD variables, at project, group or instance level. No `TF_LOG` variable on `main`, because debug logs can show values. A runner's `environment` entry and a CI/CD variable of the same name may compete. Which one wins is to be checked on your instance.

In the `opentofu-pipeline` project:

1. Protect `main` the same way: merge Maintainers, push and merge No one.
2. Settings > Repository > Protected tags > Add tag: type `v*`, choose "Create wildcard v*", set "Allowed to create" to Maintainers and click "Protect".

A tag can still be moved: a Maintainer on the "Allowed to create" list can delete it and create it again on another commit. So the Maintainers of this project control what runs with the apply identity, without a merge in `azure-infra`. Keep the Maintainer circle of both projects identical and tag only reviewed commits. For a tamper-proof include, pin the full commit SHA instead of the tag: `@<full commit SHA>`.

You should now see, in `azure-infra`: `main` as the only protected branch, no protected tags, the two `TF_VAR_` variables and no other variable. In `opentofu-pipeline`: `main` protected and the pattern `v*` under protected tags.

Premium add-on (not needed to start):

- One required approval, reset on new commits.
- Required code owner approval for `terraform/`, `modules/` and the CI configuration.

## 5. Identities and roles in Azure

Per runner pair you need two app registrations in Entra ID, `plan` and `apply`:

| Key | Role | Scope |
|---|---|---|
| `plan` | Reader | the scope the code deploys to |
| `apply` | Owner | the same scope |

Start with one resource group as the scope. `apply` gets Owner so that pipelines can also manage role assignments, locks and policies; `plan` only reads. Whoever creates app registrations and role assignments in your tenant does this part, in the portal or with the Azure CLI. Once per key, with your own name for the app registration:

```
az ad app create --display-name <name> --query appId --output tsv
az ad sp create --id <client id>
az role assignment create --assignee <client id> --role <Reader or Owner> --scope /subscriptions/<subscription id>/resourceGroups/<resource group>
```

The first command prints the client ID. Note it for each key, together with the tenant ID.

The code in `terraform/` needs the resource provider `Microsoft.Network`. It sets `resource_provider_registrations = "none"`, and the pipeline never registers providers. Whoever has the right registers it once per subscription:

```
az provider register --namespace Microsoft.Network
```

Check which providers your own code needs before you add it.

You should now see, for each key, exactly one role assignment with the right role on the right scope:

```
az role assignment list --assignee <client id> --all --output table
```

And the provider as `Registered`:

```
az provider show --namespace Microsoft.Network --query registrationState --output tsv
```

## 6. Runner host

One Linux host with Docker Engine runs both Azure runners and the `ci` runner. One `config.toml` has one section per runner:

| Section | Tag | Protected | Azure identity | Runs |
|---|---|---|---|---|
| `plan` | `protected-branch-false` | no | `plan`, Reader | merge request jobs of `azure-infra` |
| `apply` | `protected-branch-true` | yes | `apply`, Owner | all `main` jobs of `azure-infra` |
| `ci` | `ci-lint` | no | none | tests of `opentofu-pipeline` |

All three are project runners, enabled only for their project.

Requirements for this host. They are the price of using one host for both identities:

- Docker executor only. No shell executor.
- Containers unprivileged (`privileged = false`).
- No Docker socket (`/var/run/docker.sock`) in the job containers.
- The apply certificate is readable only by root and mounted only into jobs of the `apply` runner.
- Nothing else runs on the host.
- The host is patched like your other servers.

Accepted risk: on one host, the separation between merge request code and the apply certificate is Docker's container isolation alone. A container escape on this host hands over the apply identity. A second host for the `apply` runner removes this risk later. The pipeline does not change for that.

Accepted risk: every job on the `plan` runner can read the plan certificate. Everybody who can open a merge request can therefore copy it and sign in as the plan identity outside GitLab. This is accepted because the identity can only read. Never give the plan identity a write role.

Install Docker Engine and GitLab Runner from GitLab's package repository, together with the package `gitlab-runner-helper-images`. With that package the runner takes its helper image from the host. Without it, the runner pulls the helper image from `registry.gitlab.com`. Keep the major and minor version of the runner equal to those of your GitLab.

You should now see both versions and a Docker daemon that answers:

```
gitlab-runner --version
docker info --format '{{.ServerVersion}}'
```

Then check that the host reaches the outside hosts the jobs need. Each line should print an HTTP status code (any code, also 404), not an error. The list is for OpenTofu; with Terraform (`tf_implementation: terraform`), check `https://releases.hashicorp.com` and `https://registry.terraform.io` instead of `https://registry.opentofu.org`.

```
curl -sS -o /dev/null -w '%{http_code}\n' https://github.com
curl -sS -o /dev/null -w '%{http_code}\n' https://api.github.com
curl -sS -o /dev/null -w '%{http_code}\n' https://registry.opentofu.org
curl -sS -o /dev/null -w '%{http_code}\n' https://dl-cdn.alpinelinux.org
curl -sS -o /dev/null -w '%{http_code}\n' https://registry-1.docker.io/v2/
curl -sS -o /dev/null -w '%{http_code}\n' https://management.azure.com
curl -sS -o /dev/null -w '%{http_code}\n' https://login.microsoftonline.com
```

Excerpt of `/etc/gitlab-runner/config.toml` after section 8. Placeholders in `<angle brackets>`:

```toml
[[runners]]
  name = "plan"
  url = "<GitLab URL>"
  token = "<runner authentication token>"
  executor = "docker"
  environment = [
    "ARM_CLIENT_ID=<client id of plan>",
    "ARM_TENANT_ID=<tenant id>",
    "ARM_CLIENT_CERTIFICATE_PATH=/run/secrets/azure/client.pfx",
  ]
  [runners.docker]
    image = "<image>"
    privileged = false
    volumes = ["/etc/gitlab-runner/azure/plan:/run/secrets/azure:ro"]
```

The `apply` section looks the same, with its own token, `ARM_CLIENT_ID=<client id of apply>` and the volume `/etc/gitlab-runner/azure/apply:/run/secrets/azure:ro`. The `ci` section has no `ARM_*` entries and no volume.

### Proxy

If the runner reaches the internet through a forward proxy:

- Set the variables in lowercase and uppercase (`http_proxy` and `HTTP_PROXY`, `https_proxy` and `HTTPS_PROXY`, `no_proxy` and `NO_PROXY`) in the `environment` list of each runner. Put the GitLab host in `NO_PROXY` if the jobs reach it directly.
- The job image is Alpine, and the jobs download files with the busybox `wget`. It reads only the lowercase `http_proxy` (also for https URLs), ignores `no_proxy`, and does not open a CONNECT tunnel. It may not work through a proxy that requires CONNECT for https. A prepared job image with the tools built in is the expected answer.
- Set the same variables for the Docker daemon (a systemd drop-in for `docker.service`), because the daemon pulls the job images.
- The proxy must let the runner through without credentials in the job environment, for example by allowing the host's source address. Any merge request job can print its environment, so a proxy user name or password there is exposed.
- For the `curl` checks above, export `https_proxy` in the shell first.

If the proxy inspects TLS: the CA must be in the system certificate store of the job image, because `wget` and `apk` use only that store. Environment variables such as `SSL_CERT_FILE` or `GIT_SSL_CAINFO` do not reach them. A prepared job image can carry the CA.

The whole proxy section is untested. Verify it with a merge request pipeline and a main pipeline before production use.

## 7. Certificates

The runners sign in to Azure with a certificate per app registration. The key pair is created on the runner host, and the private key never leaves it.

Run as root, once per key (`plan` and `apply`). Do it in a directory only root can read, for example `/root`. Replace `<key>` with `plan` or `apply` and `<name>` with a recognisable name, for example the app registration name.

```
mkdir -p /etc/gitlab-runner/azure/<key>
chmod 0700 /etc/gitlab-runner/azure/<key>
openssl req -x509 -newkey rsa:4096 -nodes -days 365 -subj "/CN=<name>" -keyout <key>-key.pem -out <key>-cert.pem
openssl pkcs12 -export -keypbe PBE-SHA1-3DES -certpbe PBE-SHA1-3DES -macalg sha1 -passout pass: -inkey <key>-key.pem -in <key>-cert.pem -out /etc/gitlab-runner/azure/<key>/client.pfx
rm <key>-key.pem
chown root:root /etc/gitlab-runner/azure/<key>/client.pfx
chmod 0600 /etc/gitlab-runner/azure/<key>/client.pfx
```

Then upload only `<key>-cert.pem` (the public certificate) to the app registration of the same key (Certificates & secrets > Certificates).

Check the upload. The SHA-1 thumbprint printed by

```
openssl x509 -noout -fingerprint -sha1 -in <key>-cert.pem
```

must match the thumbprint shown in that app registration, and no other. `openssl` prints the fingerprint with colons. Entra shows 40 hex characters without colons. Compare them ignoring the colons. If the plan certificate lands on the apply app registration, every merge request job can sign in as Owner.

Why the legacy options: the azurerm provider's PKCS#12 decoder may reject the AES/PBKDF2 encryption that OpenSSL 3 uses by default. The PFX has no password, so no password ever sits in the job environment. The file is protected by its file permissions and by the read-only mount.

You should now see, for each key, one certificate in its app registration whose thumbprint matches, and the file owned by root with mode 0600:

```
ls -l /etc/gitlab-runner/azure/plan /etc/gitlab-runner/azure/apply
```

The certificate is valid for 365 days. Put the expiry date in a calendar and rotate in time (section 12).

## 8. Runners

Create the runners in GitLab. In `azure-infra`, for each of `plan` and `apply`: Settings > CI/CD > Runners > Create project runner.

- `plan`: tag `protected-branch-false`, "Run untagged jobs" off, "Protected" off.
- `apply`: tag `protected-branch-true`, "Run untagged jobs" off, "Protected" on.
- Lock both to the project: switch on "Lock to current projects", which is off by default.

In `opentofu-pipeline`, the same for `ci`: tag `ci-lint`, "Run untagged jobs" off, "Protected" off, locked to the project.

GitLab shows a runner authentication token once. Do not store it anywhere else. A token on the command line lands in the shell history and in the process list. Read it without echo into an environment variable on the host and let `gitlab-runner register` take it from there. `gitlab-runner register --help` lists the option `--token` with `[$CI_SERVER_TOKEN]`: the runner reads the token from that variable. If your version shows no variable there, add `--token <runner authentication token>` to the `register` command and clear the shell history afterwards.

Register each runner in its own block, with its own token. Paste the token of that runner only, and unset the variable at the end of the block. If you register a runner with another runner's token, GitLab accepts it without a warning. Then the `apply` identity could end up on the unprotected `plan` runner, and merge request jobs would sign in as Owner. Take `<image>` from your container registry or mirror; the jobs set their own image, so it is only the runner's default. `--description` sets the `name` of the entry in `config.toml`, so keep it as shown. Run the lines one at a time: `read` waits silently for the token, and pasting a whole block would feed the next line to `read`. Do not fetch an earlier `register` line with the arrow keys: it is easy to run the `plan` line again with the `apply` token, and nothing warns you.

`plan` (token of the `plan` runner, client ID of the `plan` app registration):

```
read -rs CI_SERVER_TOKEN
export CI_SERVER_TOKEN
gitlab-runner register --non-interactive --url <GitLab URL> --executor docker --docker-image <image> --description plan --env ARM_CLIENT_ID=<plan client id> --env ARM_TENANT_ID=<tenant id> --env ARM_CLIENT_CERTIFICATE_PATH=/run/secrets/azure/client.pfx --docker-volumes /etc/gitlab-runner/azure/plan:/run/secrets/azure:ro
unset CI_SERVER_TOKEN
```

`apply` (token of the `apply` runner, client ID of the `apply` app registration):

```
read -rs CI_SERVER_TOKEN
export CI_SERVER_TOKEN
gitlab-runner register --non-interactive --url <GitLab URL> --executor docker --docker-image <image> --description apply --env ARM_CLIENT_ID=<apply client id> --env ARM_TENANT_ID=<tenant id> --env ARM_CLIENT_CERTIFICATE_PATH=/run/secrets/azure/client.pfx --docker-volumes /etc/gitlab-runner/azure/apply:/run/secrets/azure:ro
unset CI_SERVER_TOKEN
```

`ci` (token of the `ci` runner), without Azure settings and without a volume:

```
read -rs CI_SERVER_TOKEN
export CI_SERVER_TOKEN
gitlab-runner register --non-interactive --url <GitLab URL> --executor docker --docker-image <image> --description ci
unset CI_SERVER_TOKEN
```

Check the three registrations. Show only the `name`, `id` and `volumes` lines of the config. Do not print the whole file, it contains the tokens. `register` adds a `/cache` volume to each entry; that is expected:

```
grep -E '^[[:space:]]*(name|id|volumes) =' /etc/gitlab-runner/config.toml
```

The entry with the volume `.../azure/plan` must have the ID of the `plan` runner. The entry with the volume `.../azure/apply` must have the ID of the protected `apply` runner. GitLab shows the ID as `#<id>` in the runner list of the project. The `ci` runner is in the runner list of the `opentofu-pipeline` project. In GitLab, each runner must show exactly one runner manager. If anything does not match, run `gitlab-runner unregister --name <name>` for that entry and register it again with the right token. GitLab shows a token only once. If it is no longer available, reset the runner's token in GitLab or create the runner again.

Check also that `config.toml` matches the excerpt in section 6: `privileged = false` and no `/var/run/docker.sock` volume.

You should now see all three runners online in GitLab, each with one manager. The waiting pipelines from section 3 start: in `opentofu-pipeline` the `test` job passes on the `ci` runner, and in `azure-infra` the `main` pipeline runs `fmt`, `validate`, `plan`, `show` and `checkov_plan` on the `apply` runner. A passing `plan_terraform` shows that the apply identity can sign in and read the resource group. Do not start `apply_terraform` or `force_release_lock_terraform` in this pipeline.

## 9. First merge request and apply

Do this with two accounts: the Developer opens the merge request, a Maintainer merges and applies.

1. As the Developer, create a branch and add a tag to the network security group in `terraform/main.tf`. Leave the `=` signs unaligned on purpose. Commit, push and open a merge request.

   You should now see `fmt_terraform` fail and the merge blocked by the failed pipeline. The other jobs of the `validate` stage pass, and the `plan` stage does not start.

2. Run `tofu fmt -recursive` (or align the line by hand), commit and push.

   You should now see all seven jobs pass on the `plan` runner. The log of `show_terraform` shows the plan, and the `Reports` tab of the merge request shows the counts under `Terraform`. As the Developer, you cannot merge.

3. As a Maintainer, review the diff and merge.

   You should now see a new `main` pipeline. `plan_terraform` runs on the `apply` runner, and the log of `show_terraform` ends with a line "Plan: x to add, y to change, z to destroy". `apply_terraform` waits for a manual start.

4. Read that plan line. If it matches the change, start `apply_terraform`.

   You should now see the job pass, and the virtual network, subnet and network security group in the resource group. In the activity log of the resource group, the caller of every write is the `apply` app registration. Under Operate > Terraform states, the state `terraform` has a new version.

## 10. Sign-off

The setup is done when these eight checks hold. Most of them were shown in sections 3 to 9. Two need a test merge request that is never merged.

| # | Check | Where it is shown |
|---|---|---|
| 1 | Both projects exist, `azure-infra` includes the component by tag, and fmt, validate, tflint, Checkov and the Checkov plan scan pass | sections 3 and 9 |
| 2 | Two app registrations with their own certificate; three project runners on the host: `plan` not protected, `apply` protected, `ci` without Azure settings, each locked to its project. With option B, `ci` runs on the `plan` machine and can read as `plan`; that is accepted | sections 7, 8 and 11 |
| 3 | A merge request by a Developer runs all checks and the plan on the `plan` runner, and a failing check blocks the merge | section 9, steps 1 and 2 |
| 4 | The `plan` runner cannot write to Azure, and a `protected-branch-true` job from a merge request never starts | test merge request below |
| 5 | After the merge, the manual apply writes as the `apply` identity, and the Developer cannot start it | section 9, steps 3 and 4 |
| 6 | One state per root module; the merge request plan runs with `-lock=false`; the `main` plan takes the lock | section 9: the logs of `plan_terraform` in the merge request pipeline and in the `main` pipeline |
| 7 | The tag in the include decides which pipeline runs | test merge request below |
| 8 | No secret in the repositories, CI/CD variables, job logs, plan artifacts or state | see below |

Test merge request, as the Developer. Add these two jobs at the end of `.gitlab-ci.yml` in a new branch, push and open a merge request:

```yaml
separation:write-from-plan:
  stage: plan
  tags: [protected-branch-false]
  image: alpine:3.22@sha256:49340b346798875b5592e5d420241f2f9cfba5f47e62ebb1446a1b34734e898f
  rules:
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"
  script:
    - wget -q -O /tmp/tofu.zip https://github.com/opentofu/opentofu/releases/download/v1.13.10/tofu_1.13.10_linux_amd64.zip
    - echo "c1f0d6b34d8328f963d3b1ad10896fae30a6c6890596190ffef477dab991090f  /tmp/tofu.zip" | sha256sum -c -
    - unzip -o -q /tmp/tofu.zip tofu -d /usr/local/bin
    - apk add --no-cache git
    - cd terraform
    # Local state, so the test never touches the real one.
    - printf 'terraform {\n  backend "local" {}\n}\n' > test_override.tf
    - tofu init
    - tofu apply -auto-approve

separation:reach-apply-runner:
  stage: plan
  tags: [protected-branch-true]
  rules:
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"
  script:
    - echo "This job must never start."
```

You should now see `separation:write-from-plan` fail with `AuthorizationFailed`, and the message names the `plan` app registration. `separation:reach-apply-runner` stays pending, and GitLab says that protected runners only take jobs from protected branches and tags. Cancel that job.

Then, in the same branch, change the tag in the include from `@v1.0.0` to `@v9.9.9` and push. You should now see that GitLab creates no pipeline and reports the missing component version instead. Close the merge request without merging it and delete the branch.

For check 8: Settings > CI/CD > Variables of `azure-infra`, of the group and (as an administrator) of the instance shows no `ARM_*` variable and nothing but the two `TF_VAR_` variables. The logs of `plan_terraform` (both pipelines), `show_terraform` and `apply_terraform` show no certificate content and no token. The repository holds no `.tfvars` file with real values, no key and no certificate.

## 11. Option B: runners in Azure with managed identities

Option A (sections 6 to 8) uses a runner host on your network with certificates. Option B puts the runners on virtual machines in Azure that carry a managed identity. The pipeline, the tags and the code do not change. Only the runner hosts and `config.toml` do.

A job can ask the metadata service of its virtual machine for a token of any identity attached to that machine. So use one machine per Azure runner: one with a user-assigned identity for `plan` and one with a user-assigned identity for `apply`. The `ci` runner runs on the `plan` machine. Its jobs can then read as `plan`, like merge request jobs; that is accepted.

1. Create the two virtual machines with Docker Engine and GitLab Runner as in section 6, each with one user-assigned managed identity. Give the identity of `plan` the Reader role and the identity of `apply` the Owner role, on the same scope as in section 5.
2. Skip section 7. In section 8, register `plan` on the `plan` machine and `apply` on the `apply` machine, with the same token blocks. Leave out `--docker-volumes` and `ARM_CLIENT_CERTIFICATE_PATH`, and use the client ID of the managed identity. For `plan`:

   ```
   gitlab-runner register --non-interactive --url <GitLab URL> --executor docker --docker-image <image> --description plan --env ARM_USE_MSI=true --env ARM_CLIENT_ID=<client id of the plan managed identity> --env ARM_TENANT_ID=<tenant id>
   ```

You should now see the same results as in sections 8 to 10. In the activity log, the caller of the writes is the managed identity of `apply`.

## 12. Rotate a certificate

Do this before the 365 days end, once per key.

1. Create a new certificate and PFX as in section 7, but write the PFX to a temporary name, for example `/etc/gitlab-runner/azure/<key>/client.pfx.new`. Use `<key>-key.pem` and `<key>-cert.pem` as in section 7 and delete the new `<key>-key.pem` afterwards.
2. Upload the new `<key>-cert.pem` to the app registration and check its thumbprint as in section 7. Leave the old certificate in place.
3. Replace the file: `mv /etc/gitlab-runner/azure/<key>/client.pfx.new /etc/gitlab-runner/azure/<key>/client.pfx`, then set owner `root:root` and mode 0600 again. The runner mounts the directory, so the next job sees the new file. Jobs that are already running keep the old one.
4. Run a pipeline that uses the key (a merge request for `plan`, a plan on `main` for `apply`) and check that the plan works.
5. Remove the old certificate from the app registration.

## 13. Add a root module

1. Create a folder at the top of the repository, for example `network/`: lower-case letters, digits, `-` and `_`, no slash. Copy `terraform/` as a start. Keep `backend "http" {}` in `versions.tf`, the version pins and `resource_provider_registrations = "none"`.
2. Add one more include to `.gitlab-ci.yml`, below the existing one. Leave `workflow` and `stages` as they are:

   ```yaml
   include:
     - component: $CI_SERVER_FQDN/<group>/opentofu-pipeline/validate-plan-apply@v1.0.0
       inputs:
         tf_root: 'terraform'
         tf_implementation: tofu
         tf_version: 1.13.10
         use_terragrunt: false
     - component: $CI_SERVER_FQDN/<group>/opentofu-pipeline/validate-plan-apply@v1.0.0
       inputs:
         tf_root: 'network'
         tf_implementation: tofu
         tf_version: 1.13.10
         use_terragrunt: false
   ```

3. Open a merge request. The new root module gets its own jobs (`plan_network` and so on) and its own state `network`.

Changes in `modules/` trigger the jobs of every root module.

Checkov exceptions are inline comments with a reason, next to the code they apply to: `#checkov:skip=<ID>:<reason>`. There are no global skips. Inline skips also apply to the plan scan (`checkov_plan_<root>` jobs), because the jobs pass the root module folder with `--repo-root-for-plan-enrichment`. This is not yet proven and is to be checked on the first real run.

Secrets never go in as inputs or CI/CD variables. Plan files and the state hold every value in clear text, including values marked as sensitive, and a masked `TF_VAR_` secret ends up in both. Decide per case how a needed secret is set: outside OpenTofu, or with write-only attributes where the provider offers them.

To use a newer version of the component, change the tag in the include and merge it like any other change.
