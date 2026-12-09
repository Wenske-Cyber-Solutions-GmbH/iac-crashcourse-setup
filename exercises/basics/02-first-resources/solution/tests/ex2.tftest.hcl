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
    condition     = azurerm_network_security_group.ex2.name == "nsg-ex2-00"
    error_message = "NSG name must be nsg-ex2-00."
  }

  assert {
    condition     = azurerm_route_table.ex2.name == "route-ex2-00"
    error_message = "Route table name must be route-ex2-00."
  }

  assert {
    condition = (
      azurerm_network_security_group.ex2.tags["owner"] == "course-07"
      && azurerm_route_table.ex2.tags["owner"] == "course-07"
    )
    error_message = "Both resources must carry the tag owner."
  }
}

run "rejects_empty_values" {
  command = plan

  variables {
    subscription_id     = ""
    resource_group_name = ""
    participant         = ""
  }

  expect_failures = [var.subscription_id, var.resource_group_name, var.participant]
}
