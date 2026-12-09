# Extra 3: State in GitLab

## Goal

This extra is about the state. You store the state of your spoke network
from Extra 2 in GitLab. Then you create drift in the portal, see the lock
with two terminal windows, and rename a resource with `moved`. You need a
GitLab account and a personal token. Duration: about 45 minutes.

## What you do

1. Go to the folder `extra/03-state-in-gitlab/start`.
2. Copy `lab2.local.tfvars` as `lab3.local.tfvars` and your state
   `terraform.tfstate` from Extra 2 here (section "Your files" below).
3. Create the token and set the `TF_HTTP_*` variables (section
   "Preparation" below).
4. Move the state: `tofu init -migrate-state`, then `yes`.
5. Plan: `tofu plan -var-file lab3.local.tfvars -var-file nonprod.tfvars`
6. In the portal, change the tag `course` on the VNet and plan again.
7. Show the lock with two terminal windows (section "Lock").
8. Rename the VNet with a `moved` block, plan, and apply the plan. Extra 4
   needs the new name in the state.

## Expected result

The outputs show the number 00.

Step 5: `No changes.`

Step 6:

```text
  # azurerm_virtual_network.spoke will be updated in-place
          ~ "course"      = "portal" -> "iac-crash-course"
Plan: 0 to add, 1 to change, 0 to destroy.
```

Step 7, in the second window:

```text
│ Error: Error acquiring the state lock
│
│ Error message: HTTP remote state already locked: ID=<lock-id>
```

Step 8:

```text
  # azurerm_virtual_network.spoke has moved to azurerm_virtual_network.this
Plan: 0 to add, 0 to change, 0 to destroy.
```

## If something does not work

- `tofu init` reports `HTTP remote state endpoint requires auth`.
  `TF_HTTP_PASSWORD` does not hold a token, for example it holds your
  GitLab password. The state interface accepts only tokens.
- The second window also reports `requires auth`. The `TF_HTTP_*` variables
  apply only in the window where you set them. Set them again there.
- Every run fails with `Error acquiring the state lock`, although no other
  run is active. Release the lock as described below under "Release a
  stuck lock".

## Detailed instructions

The following sections are the original instructions with all the
explanations.

### Preparation

#### Your state project

In GitLab, there is a project `iac-course/state-<number>` for you (your
two-digit number). You are Maintainer there; only you write to it. The
state of this exercise is called `lab3`, and its address is:

```text
https://<GitLab-Host>/api/v4/projects/iac-course%2Fstate-<number>/terraform/state/lab3
```

The address contains the path of your project, `iac-course/state-<number>`,
with `%2F` in place of the slash; that is how the GitLab API expects a
project path. Instead of the path, you can also use the project ID, which
GitLab shows on the project's home page. You find the host in the
invitation.

#### Personal token

For access, you need a personal token (personal access token with scope
`api`):

1. In GitLab: your avatar at the top > Edit profile > Access tokens > add
   a new token. If GitLab offers different kinds, choose the token with
   scopes (in newer versions "Legacy token").
2. Expiry date: the day after the course. Scope: `api`.
3. Copy the token right away; GitLab shows it only once.

The menu path and labels can differ a little depending on the GitLab
version. The trainer shows the way at the start of the exercise.

The token belongs **only in an environment variable**, never in a file,
never in `lab3.local.tfvars`, never in Git. Whoever has the token can write
in your name.

#### Set the environment variables

The `http` backend reads its settings from `TF_HTTP_*` variables. In the
code, there is only the empty block `backend "http" {}` in `versions.tf`,
so that neither host nor project nor token ends up in Git. Set the
variables in the terminal where you work.

Bash (macOS, Linux, Git Bash):

```text
export TF_HTTP_ADDRESS="https://<GitLab-Host>/api/v4/projects/iac-course%2Fstate-<number>/terraform/state/lab3"
export TF_HTTP_LOCK_ADDRESS="$TF_HTTP_ADDRESS/lock"
export TF_HTTP_UNLOCK_ADDRESS="$TF_HTTP_ADDRESS/lock"
export TF_HTTP_LOCK_METHOD="POST"
export TF_HTTP_UNLOCK_METHOD="DELETE"
export TF_HTTP_USERNAME="<your GitLab username>"
read -rs TF_HTTP_PASSWORD
echo
export TF_HTTP_PASSWORD
```

`read -rs` asks for the token without showing it and keeps it out of the
shell history. Paste it and confirm with Enter. The `echo` then adds a new
line, so the next input does not start behind the hidden line.

PowerShell:

```text
$env:TF_HTTP_ADDRESS = "https://<GitLab-Host>/api/v4/projects/iac-course%2Fstate-<number>/terraform/state/lab3"
$env:TF_HTTP_LOCK_ADDRESS = "$env:TF_HTTP_ADDRESS/lock"
$env:TF_HTTP_UNLOCK_ADDRESS = "$env:TF_HTTP_ADDRESS/lock"
$env:TF_HTTP_LOCK_METHOD = "POST"
$env:TF_HTTP_UNLOCK_METHOD = "DELETE"
$env:TF_HTTP_USERNAME = "<your GitLab username>"
$secure = Read-Host "Token" -AsSecureString
$env:TF_HTTP_PASSWORD = [System.Net.NetworkCredential]::new('', $secure).Password
```

The variables apply only to the current terminal window. For the lock
exercise, you need a second window and the token again in it: keep it
safe for the day (password manager), never in a file.

#### Your files

1. Go to the `start/` folder of this exercise. It contains the solution of
   Extra 2 plus the empty `backend "http" {}` block.
2. Copy your file `lab2.local.tfvars` from Extra 2 here under the name
   `lab3.local.tfvars` (subscription ID, resource group, number).
3. Also copy the file `terraform.tfstate` from the folder of your Extra 2
   (`start/` or `solution/`, depending on where you applied) here. This is
   your existing local state.

   If there are no resources from Extra 2 (exercise not applied, or
   resources deleted), skip this step and the move in the next section: run
   `tofu init` and then
   `tofu apply -var-file lab3.local.tfvars -var-file nonprod.tfvars`. The
   state is then created directly in GitLab. Continue at "Drift".

The state file does not belong in Git; `.gitignore` excludes it. The file
from Extra 2 is yours and is your backup: delete it (and the copy here)
only after the move to GitLab has worked (see next section).

### Move the state to GitLab

```text
tofu init -migrate-state
```

OpenTofu notices that there is a local state and a new backend, and asks
whether the existing state should be copied to the new backend. Answer
`yes`. Then check that nothing has changed:

```text
tofu plan -var-file lab3.local.tfvars -var-file nonprod.tfvars
```

Expected: `No changes.` Your state is now in GitLab. In GitLab, you see it in
the project under Operate > Terraform states, entry `lab3`. You can now
delete the local file `terraform.tfstate` or, to be safe, rename it;
OpenTofu no longer uses it.

### Drift: reality differs from the code

Drift happens when someone changes a resource outside of OpenTofu, for
example in the Azure portal. Try it:

1. In the Azure portal, open your VNet `vnet-spoke-nonprod-<number>` and,
   under Tags, change the value of `course` (for example to `portal`). As
   a guest, first switch to the directory of the sandbox (see
   `setup/README.md`, sign-in to the sandbox), otherwise you do not see
   your resource group.
2. Run:

   ```text
   tofu plan -var-file lab3.local.tfvars -var-file nonprod.tfvars
   ```

The plan reads the actual state from Azure and compares it with the code.
Expected: the VNet appears with `~` (change in place), the tag `course`
is to be set back to the value from the code, so about
`Plan: 0 to add, 1 to change, 0 to destroy.` The code is the target; the
change made in the portal is undone.

Do not apply the fix yet: you use the open change right away for the lock
exercise.

### Lock

While `plan` and `apply` are running, OpenTofu locks the state in GitLab.
You can see this on your own, with two terminal windows. For that, you need
an open change that forces `apply` to ask for confirmation: the change you
made in the portal in the drift section. Without an open change, `apply`
ends right away and releases the lock again.

1. Window 1: `tofu apply -var-file lab3.local.tfvars -var-file nonprod.tfvars`.
   Do **not** answer the question "Do you want to perform these actions?".
   As long as the question is open, this window holds the lock.
2. Window 2: set the `TF_HTTP_*` variables (see above) and, in the same
   folder, start `tofu plan -var-file lab3.local.tfvars -var-file nonprod.tfvars`.
   Expected: `Error acquiring the state lock`, with the information about
   who holds the lock.
3. Window 1: answer `yes`. The apply sets the tag `course` back to the
   value from the code and releases the lock; the plan in window 2 works
   again afterwards and reports `No changes.`

Remember: a change in the portal is not a change in the code. The next
apply undoes it, or the plan shows a change that nobody expects.

This is how the lock prevents two people or two pipelines from writing to
the same state at the same time.

#### Release a stuck lock

If a run breaks off (laptop closed, terminal closed), the lock can stay in
place. Then all further runs fail with `Error acquiring the state lock`.
First check that no run is really active anymore, then release the lock in
GitLab: in the project under Operate > Terraform states, unlock the entry
`lab3`. You may do that as Maintainer of your state project. Alternatively,
you can do it on the command line with `tofu force-unlock <LOCK-ID>`; the
ID is in the error message. Use this only if nobody else is working with
this state.

Never release a lock while another run could still be writing: that is
exactly the case the lock prevents.

### Rename a resource: the `moved` block

In the code, your VNet is called `azurerm_virtual_network.spoke`. From
Extra 4 on, it should be called `azurerm_virtual_network.this`, like the
other resources. If you only rename the name in the code, without doing
anything else, OpenTofu sees an old resource that disappears and a new one
that is created: it would delete the VNet and create it again, together
with subnets and associations. You do not want that.

A `moved` block tells OpenTofu that it is the same object under a new name.

Task: in `main.tf`, change the resource name from `spoke` to `this` (also
in the places that use `azurerm_virtual_network.spoke`: in
`azurerm_subnet.this` and in `outputs.tf`) and add this before the
resource:

```hcl
moved {
  from = azurerm_virtual_network.spoke
  to   = azurerm_virtual_network.this
}
```

Then run
`tofu plan -var-file lab3.local.tfvars -var-file nonprod.tfvars`.
Expected: OpenTofu reports that
`azurerm_virtual_network.spoke` is moved to `azurerm_virtual_network.this`,
and ends with

```text
Plan: 0 to add, 0 to change, 0 to destroy.
```

Nothing is created and nothing is deleted; only the name changes in the
state. Apply the plan
(`tofu apply -var-file lab3.local.tfvars -var-file nonprod.tfvars`). You
find the solution in `solution/`.

Leave the `moved` block in the code: it does no harm and helps every other
state that still holds the old address.

### Wrap-up

Do **not** run `tofu destroy`. The resources stay in place, and your state
is in GitLab; Extra 4 builds on it.

If you missed Extra 3, take over `solution/` and continue with Extra 4.
In any case, copy your file `lab3.local.tfvars` (or `lab2.local.tfvars`
under this name) to `solution/`; it is not there. What to do next depends
on your starting point:

- You have resources from Extra 2 and a local state: copy
  `terraform.tfstate` to `solution/`, set the `TF_HTTP_*` variables and run
  `tofu init -migrate-state`. A following
  `tofu plan -var-file lab3.local.tfvars -var-file nonprod.tfvars` shows
  the rename by the `moved` block as a pending change
  (`0 to add, 0 to change, 0 to destroy`); with
  `tofu apply -var-file lab3.local.tfvars -var-file nonprod.tfvars`
  you accept it.
- You have no resources: `tofu init`, then
  `tofu apply -var-file lab3.local.tfvars -var-file nonprod.tfvars`. The
  state is created directly in GitLab; the `moved` block then has no effect
  and does no harm.
