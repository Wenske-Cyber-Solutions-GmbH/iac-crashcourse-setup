mock_provider "azurerm" {
  mock_data "azurerm_resource_group" {
    defaults = {
      location = "swedencentral"
    }
  }
}

variables {
  subscription_id     = "00000000-0000-0000-0000-000000000000"
  resource_group_name = "rg-test"
  participant         = "00"
}

run "creates_nsg_and_route_table" {
  command = apply

  assert {
    condition     = azurerm_network_security_group.lab1.name == "nsg-lab1-00"
    error_message = "NSG name must be nsg-lab1-00."
  }

  assert {
    condition     = azurerm_route_table.lab1.name == "route-lab1-00"
    error_message = "Route table name must be route-lab1-00."
  }

  assert {
    condition = (
      azurerm_network_security_group.lab1.resource_group_name == "rg-test"
      && azurerm_route_table.lab1.resource_group_name == "rg-test"
    )
    error_message = "Resources must land in the given resource group."
  }

  assert {
    condition = (
      azurerm_network_security_group.lab1.location == "swedencentral"
      && azurerm_route_table.lab1.location == "swedencentral"
    )
    error_message = "Resources must use the location of the resource group."
  }

  assert {
    condition = (
      azurerm_network_security_group.lab1.tags == tomap({ managed_by = "opentofu", course = "iac-crash-course", participant = "00" })
      && azurerm_route_table.lab1.tags == tomap({ managed_by = "opentofu", course = "iac-crash-course", participant = "00" })
    )
    error_message = "Both resources must carry the three course tags."
  }
}

run "rejects_bad_participant" {
  command = plan

  variables {
    participant = "1"
  }

  expect_failures = [var.participant]
}

run "rejects_bad_subscription_id" {
  command = plan

  variables {
    subscription_id = "not-a-guid"
  }

  expect_failures = [var.subscription_id]
}

run "rejects_empty_resource_group_name" {
  command = plan

  variables {
    resource_group_name = ""
  }

  expect_failures = [var.resource_group_name]
}
