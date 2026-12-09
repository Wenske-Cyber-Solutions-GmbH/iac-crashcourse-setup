# Exercise 3: One more subnet with for_each

## Goal

You build a spoke network with two subnets and then add a third one. For
that you change no resource block, only one line in a map. For each entry
of the map, `for_each` creates a subnet, an NSG and the association between
the two. The plan shows exactly the three new objects; nothing changes on
the existing ones.

Time: about 20 minutes.

## What you do

You need the same three values as in exercise 2. If you did exercise 2,
you are already signed in to Azure.

1. Change to the folder: `cd basics/03-for-each/start`
2. In `participant.auto.tfvars`, enter your three values (subscription ID,
   resource group, number). Leave the map `subnets` below it as it is for
   now.
3. Download the provider and the naming module: `tofu init`
4. Build the network: `tofu apply`. Read the plan and answer with `yes`.
   This takes one to two minutes.
5. In `participant.auto.tfvars`, in the map `subnets`, add this line below
   `data` and save:
   `mgmt = { address_prefix = "10.30.0.128/26" }`
6. Plan: `tofu plan`
7. Create the new subnet: `tofu apply`, then `yes`.
8. Check in the portal: the network `vnet-ex3-<number>` now has three
   subnets.
9. Delete everything: `tofu destroy`, then `yes`.

If you have time left: before step 9, remove the line `data` from the map
and plan. Only the three objects of `data` disappear.

You find the finished state in `solution/participant.auto.tfvars`.

## Expected result

The outputs show the number 00.

Step 3, `tofu init`:

```text
OpenTofu has been successfully initialized!
```

Step 4, `tofu apply`. The plan creates nine objects: the network, two
subnets, two NSGs, two associations and the two helper values of the naming
module.

```text
  # azurerm_network_security_group.this["app"] will be created
  # azurerm_network_security_group.this["data"] will be created
  # azurerm_subnet.this["app"] will be created
  # azurerm_subnet.this["data"] will be created
  # azurerm_subnet_network_security_group_association.this["app"] will be created
  # azurerm_subnet_network_security_group_association.this["data"] will be created
  # azurerm_virtual_network.this will be created
  # module.naming.random_string.first_letter will be created
  # module.naming.random_string.main will be created
...
Plan: 9 to add, 0 to change, 0 to destroy.
...
Apply complete! Resources: 9 added, 0 changed, 0 destroyed.
```

Step 6, `tofu plan` with the new line:

```text
  # azurerm_network_security_group.this["mgmt"] will be created
  + resource "azurerm_network_security_group" "this" {
      ...
      + name                = "nsg-ex3-00-mgmt"
      ...
  # azurerm_subnet.this["mgmt"] will be created
  + resource "azurerm_subnet" "this" {
      + address_prefixes                              = [
          + "10.30.0.128/26",
        ]
      ...
      + name                                          = "snet-ex3-00-mgmt"
      ...
  # azurerm_subnet_network_security_group_association.this["mgmt"] will be created
  ...
Plan: 3 to add, 0 to change, 0 to destroy.
```

All three objects have the key `mgmt` in their address. `app` and `data`
do not appear in the plan.

Step 7, `tofu apply` after `yes`:

```text
Apply complete! Resources: 3 added, 0 changed, 0 destroyed.
```

Step 8: In the portal, `vnet-ex3-00` has the subnets `snet-ex3-00-app`,
`snet-ex3-00-data` and `snet-ex3-00-mgmt`.

Step 9, `tofu destroy` after `yes`:

```text
Plan: 0 to add, 0 to change, 12 to destroy.
...
Destroy complete! Resources: 12 destroyed.
```

Twelve is the nine from step 4 plus the three from step 7. Your resource
group stays.

## If something goes wrong

- The plan stops with `Subnet keys must be 2 to 10 lowercase letters, for
  example app or mgmt.` The key in the map has capital letters or digits,
  or is too long. Write it in lowercase, for example `mgmt`.
- Step 6 shows `No changes.`. The file `participant.auto.tfvars` is not
  saved, or the line is outside the curly braces of `subnets`.
- The apply in step 7 reports an error about the address range. The new
  range must be inside `10.30.0.0/24` and must not overlap with `app`
  (`10.30.0.0/26`) and `data` (`10.30.0.64/26`). Use `10.30.0.128/26` as
  above.
- The plan stops with `ERROR: Please run 'az login' to setup account.` Sign
  in as in exercise 2, step 1.
