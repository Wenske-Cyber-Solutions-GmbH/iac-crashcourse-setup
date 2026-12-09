# Creates real resources in Azure and destroys them again; run only on purpose with -test-directory=tests/integration.

run "apply" {
  command = apply

  assert {
    condition     = can(regex("(?i)/resourceGroups/${var.resource_group_name}/providers/Microsoft.Network/virtualNetworks/vnet-spoke-nonprod-${var.participant}$", output.vnet_id))
    error_message = "vnet_id must be the ID of vnet-spoke-nonprod-<participant> in the participant's resource group."
  }

  assert {
    condition     = azurerm_virtual_network.spoke.location == data.azurerm_resource_group.lab.location
    error_message = "The VNet must be in the location of the resource group."
  }

  assert {
    condition     = sort(keys(output.subnet_ids)) == tolist(["app", "data"]) && sort(keys(output.nsg_ids)) == tolist(["app", "data"])
    error_message = "subnet_ids and nsg_ids must contain exactly the keys app and data."
  }

  assert {
    condition = alltrue([
      for key, id in output.subnet_ids :
      can(regex("(?i)/virtualNetworks/vnet-spoke-nonprod-${var.participant}/subnets/snet-spoke-nonprod-${var.participant}-${key}$", id))
    ])
    error_message = "Every subnet ID must belong to the spoke VNet and carry its key in the name."
  }

  assert {
    condition = alltrue([
      for key, id in output.nsg_ids :
      can(regex("(?i)/networkSecurityGroups/nsg-spoke-nonprod-${var.participant}-${key}$", id))
    ])
    error_message = "Every NSG ID must carry its subnet key in the name."
  }

  assert {
    condition     = azurerm_virtual_network.spoke.tags["participant"] == var.participant && azurerm_virtual_network.spoke.tags["managed_by"] == "opentofu"
    error_message = "Tags managed_by and participant must be set."
  }
}
