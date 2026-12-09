# Extra 4: The spoke network as a module

## Goal

This extra builds on `basics/05-module`. You move the spoke network from
Extra 3 into a module, without creating it again. With the same module, you
build a second network for prod. Duration: about 40 minutes.

## What you do

1. Go to the folder `extra/04-spoke-module/start`.
2. Copy `lab3.local.tfvars` from Extra 3 here as `lab4.local.tfvars`. The
   `TF_HTTP_*` variables from Extra 3 stay set.
3. Run `tofu init` and check the starting point:
   `tofu plan -var-file lab4.local.tfvars -var-file nonprod.tfvars`
4. Create the module, the module call and `moved.tf`, as described below in
   steps 1 to 3.
5. Run `tofu init`.
6. Plan: `tofu plan -var-file lab4.local.tfvars`
7. Create the resources: `tofu apply -var-file lab4.local.tfvars`, then `yes`.

## Expected result

The outputs show the number 00.

Step 3: `No changes.`

Step 6, shortened:

```text
  # azurerm_virtual_network.this has moved to module.spoke["nonprod"].azurerm_virtual_network.this
  ...
  # module.spoke["prod"].azurerm_virtual_network.this will be created
  ...
Plan: 9 to add, 0 to change, 0 to destroy.
```

Step 7:

```text
Apply complete! Resources: 9 added, 0 changed, 0 destroyed.
```

## If something does not work

- The plan wants to delete nonprod; the line shows `to destroy` greater
  than 0. A `moved` block is missing or names the wrong address. Do not
  approve the plan and compare with `solution/moved.tf`.
- The plan stops with `Module not installed`. After a new module call,
  `tofu init` is missing.
- `tofu init` reports `HTTP remote state endpoint requires auth`. Set the
  `TF_HTTP_*` variables in this terminal as in Extra 3.

## Detailed instructions

The following sections are the original instructions with all the
explanations.

### Root module and child module

Every folder where you run OpenTofu is the **root module**. It has the
state, the backend and the provider configuration. A **child module** is a
folder that the root module calls with a `module` block. It has no state of
its own; its resources are in the state of the root module, with an address
prefix:

```text
azurerm_virtual_network.this                      (Extra 3, root module)
module.spoke["nonprod"].azurerm_virtual_network.this   (Extra 4, in the module)
```

The key `"nonprod"` exists because the call uses `for_each`: a module block
then creates one instance per entry of the variable `spokes`.

### Preparation

1. Go to the `start/` folder of this exercise. It contains the solution of
   Extra 3.
2. Copy `lab3.local.tfvars` from Extra 3 here under the name
   `lab4.local.tfvars`.
3. Leave the `TF_HTTP_*` variables from Extra 3 set: you keep working with
   the same state `lab3`. It contains your nonprod resources; a new, empty
   state would not know them.
4. Run `tofu init` and check the starting point:

   ```text
   tofu plan -var-file lab4.local.tfvars -var-file nonprod.tfvars
   ```

   Expected: `No changes.`

### Step 1: Create the module

Create the folder `modules/spoke/` and move the resources from `main.tf`
there: the VNet, the subnets, the NSGs and the associations, plus the call
of the naming module. Three things change in the module:

- The values that used to come from variables of the root module become
  inputs of the module: `name_suffix` (list, replaces `environment` and
  `participant` in the name), `resource_group_name`, `location`,
  `address_space`, `subnets` and `tags`.
- The data source `data "azurerm_resource_group"` stays in the root module.
  The module only gets the name and the location.
- The module gets its own `outputs.tf` with `vnet_id`, `vnet_name`,
  `subnet_ids`, `nsg_ids` and `association_ids`. In the root module, the
  output `spokes` combines `vnet_id`, `subnet_ids` and `nsg_ids` per
  environment; it replaces the outputs from Extra 3.

A child module also declares which provider it needs (`required_providers`,
in your case at the top of `modules/spoke/main.tf`), but without a
`provider` block: it inherits the configuration from the root module.

The names of the resources must not change. So the naming module inside the
module gets `suffix = var.name_suffix`, and the root module passes
`["spoke", each.key, var.participant]`: for `nonprod`, that gives
`vnet-spoke-nonprod-<number>` as before.

### Step 2: Call the module

In the root module, replace the variables `environment`, `address_space` and
`subnets` with a single variable `spokes`: a map whose keys are `nonprod`
and `prod` and whose values contain address space and subnets. The default
for `prod` uses `10.31.0.0/24`; the one for `nonprod` stays `10.30.0.0/24`.
Never set `spokes` again without the key `nonprod` (for example through
your own `.tfvars` file with only `prod`): then the target of the `moved`
blocks (`module.spoke["nonprod"]`) is missing, and OpenTofu would delete
your nonprod network. You no longer need the file `nonprod.tfvars`.
OpenTofu reads it only if you pass it with `-var-file`; leave it out from
now on. If you pass it anyway, OpenTofu warns about values for variables
that no longer exist (`Value for undeclared variable`). You can also delete
the file.

The call:

```hcl
module "spoke" {
  source   = "./modules/spoke"
  for_each = var.spokes

  name_suffix         = ["spoke", each.key, var.participant]
  resource_group_name = data.azurerm_resource_group.lab.name
  location            = data.azurerm_resource_group.lab.location
  address_space       = each.value.address_space
  subnets             = each.value.subnets
  tags                = local.tags
}
```

### Step 3: Take over the nonprod resources

Without anything more, OpenTofu would see something different here: the
addresses of the existing resources disappear, and new ones appear in
`module.spoke["nonprod"]`. The plan would delete everything and create it
again. The file `moved.tf` prevents that; it maps each old address to the
new one:

```hcl
moved {
  from = azurerm_virtual_network.this
  to   = module.spoke["nonprod"].azurerm_virtual_network.this
}
```

The subnets, the NSGs and the associations need the same. A `moved` block
without a key moves all instances of a resource at once (`app` and
`data`).

The block for the naming module is especially important:

```hcl
moved {
  from = module.naming
  to   = module.spoke["nonprod"].module.naming
}
```

The naming module stores two `random_string` resources in the state. It
calculates the names of your resources with `.name` from the suffix alone;
the helper value only goes into `.name_unique`. If you forget this block,
the names stay the same, but the plan would be messy: OpenTofu creates the
helper values in the module again and removes the old ones. With the block,
the existing resources move over unchanged. You find the complete file in
`solution/moved.tf`.

First load the new module. `main.tf` now calls `./modules/spoke`, and only
`tofu init` sets that up; without this step, the plan stops with
`Module not installed`:

```text
tofu init
```

Then check the plan:

```text
tofu plan -var-file lab4.local.tfvars
```

Expected:

- The nonprod resources appear as moved (`has moved to`), not as to be
  changed or to be deleted.
- The prod network is created: VNet, two subnets, two NSGs and two
  associations, plus the helper values of its naming module.
- The summary reads `Plan: 9 to add, 0 to change, 0 to destroy.` The 9 are
  your prod network: seven resources in Azure and the two helper values of
  the naming module. What matters: **0 to destroy**.

If you see a `destroy` or a `replace` there, do **not** apply the plan.
Compare `moved.tf` with the solution and check whether the name
`vnet-spoke-nonprod-<number>` is unchanged. Only with 0 to destroy:

```text
tofu apply -var-file lab4.local.tfvars
```

After that, your resource group has two VNets,
`vnet-spoke-nonprod-<number>` and `vnet-spoke-prod-<number>`.

Leave the `moved` blocks in the code, as in Extra 3: they help every state
that still holds the old addresses.

### Wrap-up

Do **not** run `tofu destroy` yet. You destroy at the end of the course
day, together with the trainer (next section).
`basics/06-merge-request` does not build on this state: it works with its
own folder in the shared project.

If you missed Extra 4, take over `solution/` and continue with
`basics/06-merge-request`.
The solution contains the module, the module call and `moved.tf`, but no
variable file: copy your `lab4.local.tfvars` (or `lab3.local.tfvars` under
this name) to `solution/`. Set the `TF_HTTP_*` variables as in Extra 3 and
run this in `solution/`:

```text
tofu init
tofu plan -var-file lab4.local.tfvars
```

If you have a state from Extra 3 (resources and `lab3` state in GitLab),
the plan must show nonprod as moved and `0 to destroy`. Without existing
resources, it creates both networks anew. Then apply it:

```text
tofu apply -var-file lab4.local.tfvars
```

### At the end of the course day: clean up

Together with the trainer, you remove your resources from Extra 4. Work in
the folder where you applied Extra 4 (`start/` or `solution/`). The state is
in GitLab, so you need the `TF_HTTP_*` variables including the token. If you
have closed the terminal in the meantime, set them again as in Extra 3
(section "Set the environment variables"). Then:

```text
tofu destroy -var-file lab4.local.tfvars
```

Expected: `Plan: 0 to add, 0 to change, 18 to destroy.` That is both
networks, nonprod and prod, with seven resources in Azure each and the two
helper values of their naming module. After reading, answer `yes`. Your
resource group stays, and the state `lab3` stays in GitLab without
resources.
