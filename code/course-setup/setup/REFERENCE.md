# Course setup reference: details per script

The short rebuild order is in `README.md`. This file explains what each script
does, what it checks and where secrets can end up.

Scripts that handle passwords or invitations (`gitlab/run_accounts.sh`,
`entra/invite_guests.sh` and `entra/course_accounts.sh`) run only in the
trainer's own terminal, never in an AI session. Nothing that
identifies a participant or a tenant is stored in Git. `participants.csv`
(columns `nn,name,email`, optional header row) stays outside the repository.

## GitLab (`gitlab/`)

`render.py` renders the server-side Ruby files from the `.rb.tmpl` templates.
Only participant numbers (and, for accounts, names and e-mail addresses from the
CSV) are substituted. Rendered files must go outside the repository, for
example into a temporary directory; `render.py` refuses other paths.

1. Projects (no secrets, safe to run repeatedly):

   ```text
   python3 gitlab/render.py projects --participants 00,01,02 --out "$TMPDIR/course_projects.rb"
   ```

   Run it on the GitLab server with `gitlab-rails runner` (for example through a
   run command). It creates the groups `iac-course` and `iac-course-internal`
   with the instance organization (it aborts if a group is not persisted),
   the projects `labs`, `azure-infra-course`, `state-<nn>` and the internal
   projects `course-internal` and `course-slides`, and sets: private, instance
   and group runners off, keep latest artifact off, pipeline variables for no
   one, merge only with a green pipeline and resolved threads, "Auto-cancel
   redundant pipelines" off (in the batched Lab 6 round, quick successive
   merges must not cancel a pending `main` pipeline; the read-back fails if it
   is not off), and "Allow merge request pipelines to access protected
   variables and runners" off (`protect_merge_request_pipelines`, a
   `project_settings` column that GitLab v19.6.0-ee creates with default
   true; with it off, no merge request pipeline gets protected variables or
   the protected apply runner; the read-back prints `mr_protected_access=`
   and fails unless it is `false`).

   Both groups get the instance runner setting `disabled_and_unoverridable`
   (`Groups::UpdateSharedRunnersService`, GitLab v19.6.0-ee). Participants are
   Maintainers of their own `state-<nn>`; without the group setting they could
   switch instance runners back on for that project, and an instance runner
   would take its jobs. With it, GitLab rejects the change on the project
   (`app/models/project.rb`, validation `changing_shared_runners_enabled_is_allowed`).
   The read-back prints `instance_runners=` per group and fails unless it is
   `disabled_and_unoverridable`.

   Add `--protect-main` after the first content push of `azure-infra-course`
   to protect its `main` (push: no one, merge: Maintainers). Only that project
   is protected: `labs`, `course-internal`, `course-slides` and the
   `state-<nn>` projects start empty and must accept their first push, and
   participants are only Reporters on `labs` anyway. Running it before the push
   blocks the push.
2. Accounts: `run_accounts.sh` in your own terminal, outside any AI session. It
   needs `GITLAB_VM_RG`, `GITLAB_VM_NAME` and `AZ_SUBSCRIPTION` in the
   environment and uses the Azure CLI profile in `AZURE_CONFIG_DIR` (default `~/.azure`).

   ```text
   bash gitlab/run_accounts.sh <participants.csv> 00 --expires <YYYY-MM-DD>
   bash gitlab/run_accounts.sh <participants.csv> 03,04 --reset   # new one-time password
   ```

   Run the projects step first: the memberships need the projects. Every
   e-mail address in the CSV, also that of the test participant `00`, must not
   belong to an existing GitLab user; GitLab refuses a second account with the
   same address and the run prints FAIL for that row. `--expires` sets that
   expiry date on every course membership and checks it in the read-back. The
   date depends on the capstone decision (runbook, section "Final exercise"): the day after
   the course if the capstone is not offered afterwards, otherwise the day after the
   period in which participants work on the capstone; GitLab removes expired memberships in the
   background. It is a safety net, not a replacement for
   `run_remove_accounts.sh` after the course.

   The Ruby script creates `course-<nn>` as an external user (projects limit 0,
   no group creation, not an administrator, password change forced, no
   confirmation mail) and generates a random one-time password per new user on
   the server. The user name is looked up case-insensitively. An existing
   `course-<nn>` is reused only if it passes an identity check (e-mail equals
   the CSV, active (not blocked, deactivated or banned), no removal pending,
   external, not admin or bot, projects limit 0, no group creation, no group
   membership or access request, no project outside the four below); otherwise
   the run prints FAIL and changes nothing for that account. `--reset` issues a
   new password for such accounts. The read-back at the end checks every
   account and level again; any difference is a FAIL. At most 5 participants per
   run, because the run-command output keeps only its last 4 KB (the passwords
   are the last lines). Test with `00` first.

   The wrapper prints the script's state, error and output, and exits 0 only if
   the run command reports `Succeeded` with exit code 0 and was deleted
   afterwards; any FAIL in the script, any other state or a failed deletion
   ends with a non-zero exit and an `ERROR` line. The closing note ("The run
   command is deleted ...") appears only after a clean run. If the run failed,
   one-time passwords that were printed are still valid.

   Where the passwords are: briefly in the run command's instance view in Azure
   (readable with Reader and higher) and possibly in the VM agent's run-command
   folders on the GitLab VM (below). The script refuses to start if a run
   command `course-accounts` already exists or if it cannot tell (any error of
   `az vm run-command show` other than "not found"), deletes it afterwards and
   confirms the deletion (three attempts, then exit 1 and an error message).
   Note the passwords, hand them over separately from the user names and clear
   the terminal's scrollback. If the passwords must never reach Azure, run the
   rendered file over SSH on the GitLab VM instead.

   After an accounts run, clean up the run-command folders on the GitLab VM
   (section "Run-command leftovers on the VMs" below).

   The Ruby file runs as `git:git`, so the wrapper places it in a temporary
   directory owned by `git` (0700, file 0600) and removes it afterwards.

   Memberships are on projects only, never on a group: Reporter on `labs`,
   Developer on `azure-infra-course`, Maintainer on the own `state-<nn>`,
   Reporter on `iac-template/opentofu-pipeline`.
3. Projects through the same mechanism: `bash gitlab/run_projects.sh 00,01 [--protect-main]`.
   Existing groups must already be private and top level (otherwise the run
   aborts); the read-back lists group and project members and fails if a
   `course-` account is a group member. No secrets; the run command still
   names the participant numbers (cleanup below).
4. After the course: `bash gitlab/run_remove_accounts.sh <participants.csv> [00,01]`
   removes the `course-<nn>` accounts that match the list (e-mail, external,
   not admin or bot); everything else is reported as FAIL and left untouched.
   Removal is asynchronous: GitLab blocks the account, deletes its memberships
   and schedules the deletion, which a background worker carries out later.
   Per account the run prints `scheduled` (done now: blocked, no memberships
   left, deletion scheduled), `pending` (scheduled earlier, still waiting),
   `none` (the account does not exist) or `FAIL`. If GitLab refuses the removal
   of a matching account, the script blocks the account afterwards and the
   FAIL line says whether that worked. To confirm later, run the
   same command again: every account should show `none`. Admin Area > Users
   shows the same. Every Ruby script exits 1 if any step failed, and so does
   its wrapper.

## Course runners (`runners/`)

The course uses the two project runners of the infrastructure code, which
belong to `iac-template/azure-infra`. Each runs on its own VM and holds only
its own certificate:

| GitLab runner | VM | Tag | Protected | Certificate folder |
| --- | --- | --- | --- | --- |
| `plan` | plan VM | `protected-branch-false` | no | `/etc/gitlab-runner/azure/plan` |
| `apply` | apply VM | `protected-branch-true` | yes | `/etc/gitlab-runner/azure/apply` |

The pipeline component tags its jobs `protected-branch-$CI_COMMIT_REF_PROTECTED`,
so merge request plans go to `plan` and apply jobs on the protected `main` go
to `apply`. Both runners are locked and run no untagged jobs. Their service
principals get their roles on the participant groups from `course-setup`.

1. Enable: `gitlab/run_projects.sh ... --protect-main` enables both runners
   for `azure-infra-course` (`Ci::Runner#assign_to`), after `main` is
   protected. Before that it checks each runner: exactly one project runner
   with that name in `iac-template/azure-infra`, the tags and access level
   of the table, untagged jobs off. Anything else fails and enables nothing
   for that runner.
2. Parallel jobs: `bash runners/set_concurrent.sh` sets `concurrent` in
   `config.toml` to 4 on the plan VM and 2 on the apply VM (gitlab-runner
   reloads the file by itself). The infrastructure code leaves it at the
   default of 1, which would run the 13 merge request plans of exercise 6 one
   after another. The plan VM also runs the `ci` runner, which shares these
   slots.
3. Check both sides (no secrets, changes nothing):
   `bash runners/check_course_runners.sh`. Part 1 reads `config.toml` on
   both VMs and prints `concurrent` and per entry only name, id, volumes,
   `limit` and `request_concurrency` (environment values only for the
   `ARM_*` names; never a token). It fails unless each VM has exactly one
   entry of its role with the volumes `/etc/gitlab-runner/azure/<role>` and
   `/cache`, the three `ARM_*` variables, docker, not privileged; no other
   entry on that VM reaches `/etc/gitlab-runner/azure`; the two client IDs
   differ; and `concurrent` is at least 4 (plan) and 2 (apply). Part 2 runs
   on the GitLab VM and checks that the runner with each entry's ID is that
   role's runner: description, tags, protected or not, locked, untagged jobs
   off, exactly the projects `iac-template/azure-infra` and
   `azure-infra-course`, one runner manager. It also fails unless the course
   project has exactly these two runners, instance and group runners are off
   for it, and every instance runner is paused.
4. Two negative tests before the course, in a merge request of `course-00`
   whose `.gitlab-ci.yml` adds two jobs: a job with tag
   `protected-branch-false` that tries a write in Azure shows
   `AuthorizationFailed` naming the plan identity; a job with tag
   `protected-branch-true` stays pending ("Protected runners only pick up
   jobs for protected branches and tags"). Close the merge request
   afterwards (never merge it) and delete its branch.

## Load test (`../checks/run_load_test.sh`)

`bash checks/run_load_test.sh open|report|cleanup [--count N | --participants 01,02]`
renders `checks/load_test.rb.tmpl` and runs it on the GitLab VM like the
project script (run commands `course-load-<mode>`). `open` needs
`terraform-<nn>/` on `main`: the folders terraform-01 to terraform-12 for the load test reach the
protected `main` through a merge request of the trainer (generator run plus
merge), never by a direct push.

The script on the server acts as `root`, an administrator: it pushes the
`load/<nn>` branches and opens the merge requests as `root`, so their
pipelines start as `root` and their job tokens carry an administrator's
access. A pipeline runs the commit it was created for, so these jobs run only
the reviewed `main` plus the one comment line the script adds. That holds as
long as nobody starts a new pipeline as `root` on a `load/<nn>` branch after
someone else pushed to it (Developers can push to any unprotected branch).
So: run the load test before the course, when no participant works in the
project, never during the course, and never use "Run pipeline" on a
`load/<nn>` branch. A non-admin load account would need a change in
`load_test.rb.tmpl` (author as a render parameter); that is not done.

## Run-command leftovers on the VMs

Microsoft Learn does not document where the managed Run Command handler for
Linux keeps scripts and output. Its public source code
(`Azure/run-command-handler-linux` on GitHub) keeps each run's `script.sh`,
`stdout` and `stderr` under
`/var/lib/waagent/run-command-handler/download/<name>/<sequence number>/`;
this is not checked on our VMs. What the runs leave there:

| Run command | VM | Content worth deleting |
| --- | --- | --- |
| `course-accounts` | GitLab | names, e-mail addresses, one-time passwords |
| `course-remove-accounts` | GitLab | names, e-mail addresses |
| `course-projects`, `course-runners-check`, `course-load-*` | GitLab | participant numbers, runner IDs |
| `course-runner-readback-plan`, `course-runner-readback-apply` | runner | runner names, IDs, client IDs |
| `course-runner-concurrent-plan`, `course-runner-concurrent-apply` | runner | the `concurrent` value |

After the runs, on each VM (over SSH, or with a separate run command whose
output shows only file names):

```text
sudo ls -lR /var/lib/waagent/run-command-handler/download/
sudo grep -rl "one-time password" /var/lib/waagent /var/log/azure    # GitLab VM
sudo grep -rl "glrt-" /var/lib/waagent /var/log/azure /etc/gitlab-runner   # both runner VMs: only config.toml may match
```

Delete the folders of the runs above (`sudo rm -rf <folder>`). Check any
further file a search lists before deleting it; it belongs to the VM agent.
A hit for `glrt-` outside `/etc/gitlab-runner/config.toml` means a runner token
is stored in clear text: reset that runner's token in GitLab.

To do once, in the live session: open one run-command write event in the
Activity Log of a VM (portal, Activity log, operation "Create or Update
Virtual Machine Run Command", JSON view) and check whether it keeps the
request body (script, parameters). If it does, the course-accounts script
(names, e-mails) and the register parameters stay readable there for the
Activity Log's retention; note that in the teardown.

## Entra (`entra/`)

All scripts use the Azure CLI profile in `AZURE_CONFIG_DIR` (default `~/.azure`; sign in to the
target tenant there first), stop on errors and never print tokens. Never run
them with `--debug`: that would print request bodies. They read the CSV through
`csv_rows.py` (Python `csv` module, so quoted fields work) and print
`<nn> <objectId>` per identity, which `participant_object_ids` of the course-setup
stack needs.

- `object_ids.sh <participants.csv> <domain>`: reads only. For each
  participant it looks up the guest (userType Guest, mail equal to the CSV
  address) and the course account (exactly `course-<nn>@<domain>`), with the
  same exact-match rules as `remove_identities.sh`, and prints
  `<nn> <objectId>`. It exits 1 if a participant has neither (listed as
  missing), both, or a failed lookup. Run it first; invite or create only the
  missing participants, with a CSV of just their rows.
- `invite_guests.sh <participants.csv>`: invites the participants as guests via
  `POST /v1.0/invitations` and sends the standard invitation mail. No password.
  Preferred route.
- Before the first course account (a tenant-wide decision of the tenant's
  owner, not taken by these scripts): course accounts are Members with the
  tenant's default user rights. Check the settings (read-only):
  `az rest --method GET --url https://graph.microsoft.com/v1.0/policies/authorizationPolicy --query "{apps: defaultUserRolePermissions.allowedToCreateApps, invites: allowInvitesFrom}"`.
  Recommended for the course: "Users can register applications" off
  (`allowedToCreateApps` false) and guest invitations only from admins and
  Guest Inviters (`allowInvitesFrom` `adminsAndGuestInviters`; the trainer who
  runs `invite_guests.sh` then needs such a role). Values per Microsoft Graph,
  resource type authorizationPolicy.
- `course_accounts.sh <participants.csv> <domain>`: fallback for people who
  cannot be invited. Creates cloud-only users `course-<nn>@<domain>` with
  `forceChangePasswordNextSignIn` and a random one-time password (`openssl
  rand`), sent to Graph through a pipe and printed once to the terminal. Needs Python 3 and OpenSSL.
  The output has two blocks: first `<nn> <objectId>` for
  `participant_object_ids`, then the passwords. If the run is interrupted
  (Ctrl-C), it still prints both blocks for the accounts created so far and
  names the participant whose request was cut off.
- `remove_identities.sh <participants.csv> <domain>`: after the course, removes
  both kinds: guests (userType Guest, mail equal to the CSV address) and
  fallback accounts (exactly `course-<nn>@<domain>`, mail nickname
  `course-<nn>`, userType Member). Only exact matches are deleted. All lookups
  run first; a failed lookup or an unexpected result stops the run before
  anything is deleted. Then it lists every target (address, object ID,
  creation time) and deletes only after you type `yes`. A guest created long
  before the course may be someone who used the tenant before: leave such an
  entry out (edit the CSV) and run again.
- Teardown check for what course identities created (read-only; `<start>` is
  the first course day, as `YYYY-MM-DDT00:00:00Z`):

  ```text
  az rest --method GET --url https://graph.microsoft.com/v1.0/applications --url-parameters '$filter=createdDateTime ge <start>' '$select=id,appId,displayName,createdDateTime'
  az rest --method GET --url https://graph.microsoft.com/v1.0/users --headers ConsistencyLevel=eventual --url-parameters "\$filter=userType eq 'Guest' and createdDateTime ge <start>" '$count=true' '$select=id,mail,createdDateTime'
  ```

  For each hit, the Entra admin center shows owner and audit entry (Audit
  logs, filter by date and "Initiated by"). Anything a course identity
  created is removed by hand before `remove_identities.sh` (an app
  registration outlives the account that created it).

`invite_guests.sh` and `course_accounts.sh` exit 1 if any participant failed;
the other participants are still processed and shown. `remove_identities.sh`
stops at the first failed lookup before anything is deleted; if a deletion
fails, the remaining deletions still run and the script exits 1.

Trainer sandbox accounts are not created here: each trainer uses an own sandbox
account with an MFA method.

## Tests

```text
python3 -B -m unittest discover -s tests
```

The tests exercise the scripts by behaviour; nothing talks to GitLab, Azure,
Entra or GitHub. The rendered Ruby files run against a fake GitLab
(`tests/fakes/fake_gitlab.rb`, needs `ruby` on `PATH`; without it these tests
are skipped with a message), the shell scripts run against a stub `az`
(`tests/fakes/az_stub.py`), and the runner VM scripts run on a local copy
against stub `gitlab-runner`, `curl`, `sha256sum` and `uname`
(`tests/fakes/runner_vm_stub.py`). A few static checks remain for what must
never appear in the scripts (secrets, passwords as parameters, environment
values).
