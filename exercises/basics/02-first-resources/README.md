# Exercise 2: First resources in Azure

## Goal

You create a network security group (NSG) and a route table in your
resource group, look at them in the portal and delete them again. The
workflow is the same as in exercise 1. New are the provider that talks to
Azure, the data source that reads your resource group, and the naming module
that builds the names.

The code is complete except for one spot: the tag `owner`. Time: about
20 minutes.

## What you do

You need the three values from your invitation: subscription ID, name of
your resource group and your two-digit number. The examples below are for
participant 07.

1. Sign in to the sandbox: `az login --tenant <Sandbox-Tenant-ID>`
   (as in `setup/README.md`).
2. Change to the folder: `cd basics/02-first-resources/start`
3. In `participant.auto.tfvars`, enter your three values, for example
   `resource_group_name = "rg-course-07"` and `participant = "07"`.
4. In `main.tf`, in the `locals` block at the tag `owner`, enter your
   number: `owner = "course-07"`.
5. Download the provider and the naming module: `tofu init`
6. Look at the plan: `tofu plan`
7. Create the resources: `tofu apply`. Read the plan and answer with `yes`.
8. Open your resource group in the Azure portal and look at the tags of the
   NSG and the route table.
9. In `main.tf`, change the value of `owner`, for example to
   `"course-07-test"`.
10. Plan: `tofu plan`
11. Delete the resources: `tofu destroy`, then `yes`.

Step 10 only plans. You find the finished state in `solution/`.

## Expected result

The outputs show the number 00. On your screen you see your number and your resource group.

Step 5, `tofu init`:

```text
Downloading registry.opentofu.org/Azure/naming/azurerm 0.4.4 for naming...
...
- Installed hashicorp/azurerm v4.81.0 (signed, key ID 0C0AF313E5FD9F80)
...
OpenTofu has been successfully initialized!
```

Afterwards the folder contains the subfolder `.terraform`.

Step 6, `tofu plan`:

```text
  # azurerm_network_security_group.ex2 will be created
  + resource "azurerm_network_security_group" "ex2" {
      + id                  = (known after apply)
      + location            = "swedencentral"
      + name                = "nsg-ex2-00"
      + resource_group_name = "rg-course-00"
      + security_rule       = (known after apply)
      + tags                = {
          + "course"      = "iac-crash-course"
          + "managed_by"  = "opentofu"
          + "owner"       = "course-00"
          + "participant" = "00"
        }
    }

  # azurerm_route_table.ex2 will be created
  ...
  # module.naming.random_string.first_letter will be created
  ...
  # module.naming.random_string.main will be created
  ...
Plan: 4 to add, 0 to change, 0 to destroy.
```

Two of the four objects are the NSG and the route table. The two
`random_string` are helper values of the naming module. They exist only in
the state; nothing is created in Azure for them.

Step 7, `tofu apply` after `yes`:

```text
azurerm_network_security_group.ex2: Creation complete after 3s [id=/subscriptions/<subscription-id>/resourceGroups/rg-course-00/providers/Microsoft.Network/networkSecurityGroups/nsg-ex2-00]
azurerm_route_table.ex2: Creation complete after 4s [id=/subscriptions/<subscription-id>/resourceGroups/rg-course-00/providers/Microsoft.Network/routeTables/route-ex2-00]

Apply complete! Resources: 4 added, 0 changed, 0 destroyed.
```

Step 8: In the portal, `nsg-ex2-00` and `route-ex2-00` are in your group,
both with the tag `owner` and your value.

Step 10, the tag is changed:

```text
  # azurerm_network_security_group.ex2 will be updated in-place
  ~ resource "azurerm_network_security_group" "ex2" {
        id                  = "/subscriptions/<subscription-id>/resourceGroups/rg-course-00/providers/Microsoft.Network/networkSecurityGroups/nsg-ex2-00"
        name                = "nsg-ex2-00"
      ~ tags                = {
            "course"      = "iac-crash-course"
            "managed_by"  = "opentofu"
          ~ "owner"       = "course-00" -> "course-00-test"
            "participant" = "00"
        }
        # (3 unchanged attributes hidden)
    }

  # azurerm_route_table.ex2 will be updated in-place
  ...
Plan: 0 to add, 2 to change, 0 to destroy.
```

Both resources stay and are only changed (`~`).

Step 11, `tofu destroy` after `yes`:

```text
Plan: 0 to add, 0 to change, 4 to destroy.
...
Destroy complete! Resources: 4 destroyed.
```

Your resource group stays. The code only reads it.

## If something goes wrong

- The plan stops with `Error: Invalid value for variable`, for example with
  `participant must be exactly two digits, for example 07.` A value is
  missing in `participant.auto.tfvars` or it has the wrong form. The message
  names the variable.
- The plan stops with `ERROR: Please run 'az login' to setup account.` You
  are not signed in to Azure in this terminal. Do step 1 and plan again.
- In the portal, `owner` has no value. The gap in `main.tf` stayed empty.
  Enter the value and run `tofu apply`.
- Your resource group is missing in the portal. As a guest, you first have
  to switch to the sandbox directory in the portal (`setup/README.md`,
  section "Sign in to the sandbox").
