# Exercise 5: One module, used twice

## Goal

You use one module for two networks. The module `spoke` in the folder
`modules/spoke` builds a network with two subnets, one NSG each and the
associations. `main.tf` calls it once for nonprod. You copy the call for
prod and change the name and two values in it. You do not change the code
of the module.

Time: about 25 minutes.

## What you do

You need the same three values as in exercise 2 and a sign-in to Azure
(exercise 2, step 1).

1. Change to the folder: `cd basics/05-module/start`
2. In `participant.auto.tfvars`, enter your three values.
3. Download the provider and the modules: `tofu init`
4. Build the network for nonprod: `tofu apply`, then `yes`.
5. In `main.tf`, copy the whole block `module "spoke_nonprod"` and paste it
   below. Change three things in the copy: the name of the block to
   `spoke_prod`, `environment` to `"prod"` and `address_space` to
   `["10.31.0.0/24"]`. Save.
6. Register the new module call: `tofu init`
7. Plan: `tofu plan`
8. Build the network for prod: `tofu apply`, then `yes`.
9. Check in the portal: your group now has two networks.
10. Delete both networks: `tofu destroy`, then `yes`.

If you have time left: before step 10, run `tofu state list` and compare
the addresses of the two calls.

You find the finished state in `solution/main.tf`.

## Expected result

The outputs show the number 00.

Step 3, `tofu init`:

```text
- spoke_nonprod in modules/spoke
Downloading registry.opentofu.org/Azure/naming/azurerm 0.4.4 for spoke_nonprod.naming...
...
OpenTofu has been successfully initialized!
```

Step 4, `tofu apply` after `yes`. All addresses start with
`module.spoke_nonprod`. The network is called `vnet-ex5-nonprod-00`.

```text
Plan: 9 to add, 0 to change, 0 to destroy.
...
Apply complete! Resources: 9 added, 0 changed, 0 destroyed.
```

Step 6, `tofu init` after copying:

```text
- spoke_prod in modules/spoke
Downloading registry.opentofu.org/Azure/naming/azurerm 0.4.4 for spoke_prod.naming...
...
OpenTofu has been successfully initialized!
```

Step 7, `tofu plan`:

```text
  # module.spoke_prod.azurerm_network_security_group.this["app"] will be created
  # module.spoke_prod.azurerm_network_security_group.this["data"] will be created
  # module.spoke_prod.azurerm_subnet.this["app"] will be created
  # module.spoke_prod.azurerm_subnet.this["data"] will be created
  # module.spoke_prod.azurerm_subnet_network_security_group_association.this["app"] will be created
  # module.spoke_prod.azurerm_subnet_network_security_group_association.this["data"] will be created
  # module.spoke_prod.azurerm_virtual_network.this will be created
  + resource "azurerm_virtual_network" "this" {
      + address_space                  = [
          + "10.31.0.0/24",
        ]
      ...
      + name                           = "vnet-ex5-prod-00"
      ...
  # module.spoke_prod.module.naming.random_string.first_letter will be created
  # module.spoke_prod.module.naming.random_string.main will be created
...
Plan: 9 to add, 0 to change, 0 to destroy.
```

Nine new objects, all with `module.spoke_prod` at the front. Nothing
changes on nonprod: `0 to change`, `0 to destroy`.

Step 8, `tofu apply` after `yes`:

```text
Apply complete! Resources: 9 added, 0 changed, 0 destroyed.
```

Step 9: In the portal, there are `vnet-ex5-nonprod-00` with `10.30.0.0/24`
and `vnet-ex5-prod-00` with `10.31.0.0/24`.

Step 10, `tofu destroy` after `yes`:

```text
Plan: 0 to add, 0 to change, 18 to destroy.
...
Destroy complete! Resources: 18 destroyed.
```

Your resource group stays.

## If something goes wrong

- The plan stops with this message:

  ```text
  Error: Module not installed

    on main.tf line 31:
    31: module "spoke_prod" {

  This module is not yet installed. Run "tofu init" to install all modules
  required by this configuration.
  ```

  Step 6 is missing. Every new module call needs `tofu init`, even if the
  module is in a local folder.
- The plan shows `9 to destroy`. You renamed the block `spoke_nonprod`
  instead of copying it. That would delete nonprod. Do not approve such a
  plan: restore the block and paste the copy below it.
- `Error: Duplicate module call` appears. Both blocks have the same name.
  Rename the copy to `spoke_prod`.
- `environment must be nonprod or prod.` appears. The value is spelled
  differently in the copy, for example `"Prod"`. Write it in lowercase.
