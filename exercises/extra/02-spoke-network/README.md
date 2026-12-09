# Extra 2: Spoke network

## Goal

This extra builds on `basics/03-for-each`. You add a spoke network with two
subnets and one NSG each, using `for_each`, validation rules and the file
`nonprod.tfvars` for the values of the environment. The resource group
already exists; the exercise only reads it. The resources stay in place at
the end, because Extra 3 builds on them. Duration: about 40 minutes.

## What you do

1. Go to the folder `extra/02-spoke-network/start`.
2. Create `lab2.local.tfvars` with your three values.
3. Copy `solution/nonprod.tfvars` to `start/`.
4. Complete `main.tf` and `outputs.tf`. The steps are in the TODO comments
   at the end of `variables.tf`.
5. Run `tofu init`.
6. Plan: `tofu plan -var-file lab2.local.tfvars -var-file nonprod.tfvars`
7. Create the resources: `tofu apply -var-file lab2.local.tfvars -var-file nonprod.tfvars`,
   then `yes`.
8. In `nonprod.tfvars`, add the subnet `mgmt` and plan as in step 6. Then
   remove the line again.
9. Do not run `tofu destroy`.

## Expected result

The numbers for the number 00:

Step 6:

```text
Plan: 9 to add, 0 to change, 0 to destroy.
```

That is seven resources in Azure (`vnet-spoke-nonprod-<number>`, two
subnets, two NSGs, two associations) and two helper values.

Step 8:

```text
Plan: 3 to add, 0 to change, 0 to destroy.
```

## If something does not work

- The plan stops with `environment must be nonprod or prod.` In
  `nonprod.tfvars`, the value is spelled differently, for example
  `"Nonprod"`.
- After step 8, the plan stops with `Subnet keys must consist of 2 to 10
  lowercase letters, for example app or data.` Write the key in lowercase,
  that is `mgmt`.
- You get stuck while completing the code. Apply the solution as described
  below under "Wrap-up". Extra 3 needs the resources.

## Detailed instructions

The following sections are the original instructions with all the
explanations.

### Preparation

1. If needed, sign in again, as in Extra 1
   (`az login --tenant <Sandbox-Tenant-ID>`).
2. Go to the `start/` folder of this exercise.
3. As in Extra 1, create a file `lab2.local.tfvars` (ignored by Git):

   ```text
   subscription_id     = "<Subscription-ID>"
   resource_group_name = "<name of your resource group>"
   participant         = "<two-digit number, e.g. 07>"
   ```

   The values that belong to the environment (address space, subnets) come
   from a second file, `nonprod.tfvars`. Copy it from `solution/` to your
   `start/` folder; details follow further down.

### Variables and validation rules

The file `variables.tf` is given. Besides the variables from Extra 1, it
contains three new ones, each with a validation rule. A validation rule
rejects wrong input at `plan`, before anything happens in Azure.

| Variable        | Meaning                              | Default                                           | Validation rule                              |
|-----------------|--------------------------------------|---------------------------------------------------|----------------------------------------------|
| `environment`   | Environment, part of the resource names | `nonprod`                                      | only `nonprod` or `prod`                     |
| `address_space` | Address space of the VNet            | `["10.30.0.0/24"]`                                | at least one entry, each a CIDR block        |
| `subnets`       | Subnets, one entry per key           | `app` (`10.30.0.0/26`), `data` (`10.30.0.64/26`)  | key: 2 to 10 lowercase letters               |

Try out a validation rule: for a test, add `-var 'environment=test'` to the
`plan`. OpenTofu stops with the error message from `variables.tf`.

### Values per environment: `nonprod.tfvars`

The file `solution/nonprod.tfvars` shows how to keep the values of an
environment apart from the code: **one file per environment**. The code
stays the same; only the file you pass in the command changes. For a
production environment, you would add a `prod.tfvars` with different
values. In the command, you pass your own file and the file of the
environment:

```text
tofu plan -var-file lab2.local.tfvars -var-file nonprod.tfvars
```

The file contains no secrets and no IDs, so it belongs in Git.

### Task

In `start/`, add the files `main.tf` and `outputs.tf`. The steps are in the
TODO comments at the end of `variables.tf`. If you get stuck, you find the
solution in `solution/`.

#### `for_each` instead of copying

You need two subnets and two NSGs, maybe three later. Instead of copying
every block, you write it once and set `for_each = var.subnets`. OpenTofu
then creates one instance per entry of the map; inside the block,
`each.key` gives the key (`app`, `data`) and `each.value` gives the values
(`address_prefix`). The instances are called `azurerm_subnet.this["app"]`
and `azurerm_subnet.this["data"]`.

Why not `count`? With `count = 2`, the instances are called `[0]` and
`[1]`; they are numbered only by their position. If you remove the first
subnet, the second one moves to `[0]`, and OpenTofu wants to change or
replace it, although you did not touch it. With `for_each`, every instance
has a fixed name: if you remove `app`, you remove only `app`. Rule of
thumb: `count` for "this many identical things" (also `0` or `1` as a
switch), `for_each` for everything that has its own name.

The association (`azurerm_subnet_network_security_group_association`) uses
the same key: the subnet `app` gets the NSG `app`, through
`azurerm_subnet.this[each.key]` and
`azurerm_network_security_group.this[each.key]`.

### Steps

```text
tofu init
tofu plan -var-file lab2.local.tfvars -var-file nonprod.tfvars
tofu apply -var-file lab2.local.tfvars -var-file nonprod.tfvars
```

The plan creates one VNet, two subnets, two NSGs and two associations, so
seven resources in Azure. In addition, there are two helper values
(`random_string`) of the naming module that exist only in the state. So the
line reads `Plan: 9 to add, 0 to change, 0 to destroy.` (7 of them in
Azure). The names are `vnet-spoke-nonprod-<number>`; the subnets and NSGs
carry the key as an ending, for example `snet-spoke-nonprod-<number>-app`.

The names come from the naming module, with one exception: the subnet name
and the NSG name are the module name plus `-<key>`. The key is the only
part that does not come from the module; it tells the instances apart.

After the apply, you see the outputs:

- `vnet_id`: ID of the VNet,
- `subnet_ids`: IDs of the subnets, one per key,
- `nsg_ids`: IDs of the NSGs, one per key.

### Add a subnet

In `nonprod.tfvars`, add a third entry, for example
`mgmt = { address_prefix = "10.30.0.128/26" }`, and run
`tofu plan -var-file lab2.local.tfvars -var-file nonprod.tfvars`. Only new
resources for `mgmt` are added (subnet, NSG and association:
`Plan: 3 to add, 0 to change, 0 to destroy.`); `app` and `data` stay
unchanged. That is the advantage of `for_each`. Then undo the change and do
**not** apply it.

### Wrap-up

Do **not** run `tofu destroy`. The resources stay in place: Extra 3 stores
its state in GitLab, and in Extra 4 you move the resources into a module.

If you do not finish Extra 2, apply the solution. To do that, copy your
`lab2.local.tfvars` to `solution/` and run this there:

```text
tofu init
tofu apply -var-file lab2.local.tfvars -var-file nonprod.tfvars
```

Extra 3 then takes over the state from `solution/`.
