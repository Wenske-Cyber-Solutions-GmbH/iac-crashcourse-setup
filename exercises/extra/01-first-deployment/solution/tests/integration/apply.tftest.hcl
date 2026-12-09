# Creates real resources in Azure and destroys them again; run only on purpose with -test-directory=tests/integration.

run "apply" {
  command = apply

  assert {
    condition     = can(regex("(?i)/resourceGroups/${var.resource_group_name}/providers/Microsoft.Network/networkSecurityGroups/nsg-lab1-${var.participant}$", output.nsg_id))
    error_message = "nsg_id must be the ID of nsg-lab1-<participant> in the participant's resource group."
  }

  assert {
    condition     = can(regex("(?i)/resourceGroups/${var.resource_group_name}/providers/Microsoft.Network/routeTables/route-lab1-${var.participant}$", output.route_table_id))
    error_message = "route_table_id must be the ID of route-lab1-<participant> in the participant's resource group."
  }

  assert {
    condition     = azurerm_network_security_group.lab1.location == data.azurerm_resource_group.lab.location && azurerm_route_table.lab1.location == data.azurerm_resource_group.lab.location
    error_message = "NSG and route table must be in the location of the resource group."
  }

  assert {
    condition = (
      azurerm_network_security_group.lab1.name == "nsg-lab1-${var.participant}"
      && azurerm_route_table.lab1.name == "route-lab1-${var.participant}"
    )
    error_message = "Names must follow the naming module: nsg-lab1-<participant> and route-lab1-<participant>."
  }

  assert {
    condition = (
      azurerm_network_security_group.lab1.tags["managed_by"] == "opentofu"
      && azurerm_network_security_group.lab1.tags["course"] == "iac-crash-course"
      && azurerm_network_security_group.lab1.tags["participant"] == var.participant
    )
    error_message = "Tags managed_by, course and participant must be set."
  }
}
