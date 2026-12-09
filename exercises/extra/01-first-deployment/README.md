# Extra 1: First deployment

## Goal

This extra builds on `basics/02-first-resources`. You write `main.tf` and
`outputs.tf` yourself and create a network security group and a route table.
Then you read `~` (change) and `-/+` (replace) in the plan. The resource
group already exists; the exercise only reads it. Duration: about 40
minutes.

## What you do

1. Sign in to the sandbox (see "Preparation" below).
2. Go to the folder `extra/01-first-deployment/start`.
3. Create the file `lab1.local.tfvars` with your three values.
4. Create `main.tf` and `outputs.tf`. The steps are in the TODO comments at
   the end of `variables.tf`.
5. Run `tofu init`, `tofu fmt` and `tofu validate`.
6. Plan: `tofu plan -var-file lab1.local.tfvars`
7. Create the resources: `tofu apply -var-file lab1.local.tfvars`, then `yes`.
8. Change a tag, then the suffix of the names, as described below in
   "Change 1" and "Change 2". Only plan each time, then restore the old
   value.
9. Clean up: `tofu destroy -var-file lab1.local.tfvars`, then `yes`.

## Expected result

The outputs show the number 00.

Step 6:

```text
  # azurerm_network_security_group.lab1 will be created
  # azurerm_route_table.lab1 will be created
  # module.naming.random_string.first_letter will be created
  # module.naming.random_string.main will be created
Plan: 4 to add, 0 to change, 0 to destroy.
```

Step 8, first the tag, then the suffix (plan only, not applied):

```text
  # azurerm_network_security_group.lab1 will be updated in-place
  # azurerm_route_table.lab1 will be updated in-place
Plan: 0 to add, 2 to change, 0 to destroy.

      ~ name                = "nsg-lab1-00" -> "nsg-lab1x-00" # forces replacement
Plan: 2 to add, 0 to change, 2 to destroy.
```

Step 9:

```text
Plan: 0 to add, 0 to change, 4 to destroy.
...
Destroy complete! Resources: 4 destroyed.
```

## If something does not work

- The plan stops with `Please run 'az login' to setup account.` Sign in as
  described below under "Preparation".
- `tofu validate` reports an error in `main.tf`. Compare the line it names
  with `solution/main.tf`.
- After you change the suffix, the plan shows `2 to destroy`. That is
  intended in step 8. Do not apply the plan. Restore the suffix instead.

## Detailed instructions

The following sections are the original instructions with all the
explanations.

### Preparation

1. Sign in to the sandbox, directly in the sandbox tenant, and make the
   sandbox subscription your default subscription (as in
   `setup/README.md`). At the first sign-in, Microsoft asks for
   multi-factor authentication (MFA):

   ```text
   az login --tenant <Sandbox-Tenant-ID>
   az account set --subscription <Subscription-ID>
   ```

   If you are a guest with your company account, you need `--tenant`.
   Otherwise the Azure CLI signs you in to your own tenant.

2. Go to the `start/` folder of this exercise.
3. Your values are in the invitation: subscription ID, name of your
   resource group and your two-digit number. Put them in a file
   `lab1.local.tfvars` (ignored by Git):

   ```text
   subscription_id     = "<Subscription-ID>"
   resource_group_name = "<name of your resource group>"
   participant         = "<two-digit number, e.g. 07>"
   ```

### Task

In `start/`, add the files `main.tf` and `outputs.tf`. The steps are in the
TODO comments at the end of `variables.tf`; they also say which resource
type and which argument belong in each step. If you get stuck, you find the
solution in `solution/`.

### Steps

Run all commands in the `start/` folder.

1. Load the provider and the naming module:

   ```text
   tofu init
   ```

2. Check the code before you create anything:

   ```text
   tofu fmt
   tofu validate
   ```

   `tofu fmt` formats the files in the standard style. `tofu validate`
   checks syntax and references without asking Azure. `validate` needs the
   providers and modules from step 1.

3. Look at the plan. Nothing is created:

   ```text
   tofu plan -var-file lab1.local.tfvars
   ```

   If you did everything right, the plan ends with this line:

   ```text
   Plan: 4 to add, 0 to change, 0 to destroy.
   ```

   Two of them are the Azure resources, the NSG and the route table. The
   other two are helper values (`random_string`) that the naming module
   stores in the state; nothing is created in Azure for them. In the plan,
   check that the names are `nsg-lab1-<number>` and
   `route-lab1-<number>`.

4. Create the resources. OpenTofu shows the plan once more and asks; answer
   `yes` only after you have read it:

   ```text
   tofu apply -var-file lab1.local.tfvars
   ```

   After the apply, you see the two outputs `nsg_id` and `route_table_id`.

### Change 1: change a tag (in place)

1. In `local.tags`, change the value of `course` (for example to
   `iac-crash-course-test`).
2. Plan:

   ```text
   tofu plan -var-file lab1.local.tfvars
   ```

   Expected:

   ```text
   ~ update in-place
   Plan: 0 to add, 2 to change, 0 to destroy.
   ```

   The sign `~` means: the resource stays and is changed.
3. Set the value in `local.tags` back to `iac-crash-course`. After that,
   `tofu plan -var-file lab1.local.tfvars` reports `No changes.`

### Change 2: change the name suffix (replace)

1. In the naming module, change the suffix, for example from `"lab1"` to
   `"lab1x"`.
2. Plan:

   ```text
   tofu plan -var-file lab1.local.tfvars
   ```

   Expected:

   ```text
   -/+ destroy and then create replacement
   Plan: 2 to add, 0 to change, 2 to destroy.
   ```

The sign `-/+` means: the resource is deleted and created again, because the
name cannot be changed. The helper values of the naming module stay
unchanged, so only the two Azure resources are affected.
**Stop: do not run an apply here.** Check which resources are replaced, and
talk through the result with the trainer. In daily work, the rule is: with
`-/+` and `destroy`, look first, then decide.

3. Undo the change (suffix back to `"lab1"`) and check with
   `tofu plan -var-file lab1.local.tfvars` that it says `No changes.`

### Clean up

At the end of the exercise, remove your resources again:

```text
tofu destroy -var-file lab1.local.tfvars
```

Expected: `Plan: 0 to add, 0 to change, 4 to destroy.` (2 of them in Azure).
Answer `yes`. Your resource group stays, because it is not part of your code.
