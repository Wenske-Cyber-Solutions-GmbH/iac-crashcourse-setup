mock_provider "azurerm" {
  mock_data "azurerm_resource_group" {
    defaults = {
      location = "swedencentral"
    }
  }

  # Well-formed IDs: the provider parses them when resources refer to each other.
  mock_resource "azurerm_subnet" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Network/virtualNetworks/vnet-mock/subnets/snet-mock"
    }
  }

  mock_resource "azurerm_network_security_group" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Network/networkSecurityGroups/nsg-mock"
    }
  }
}

# Values as in participant.auto.tfvars of the solution, with test IDs.
variables {
  subscription_id     = "00000000-0000-0000-0000-000000000000"
  resource_group_name = "rg-test"
  participant         = "00"
}

run "creates_one_subnet_nsg_and_link_per_key" {
  command = apply

  assert {
    condition     = toset(keys(azurerm_subnet.this)) == toset(["app", "data", "mgmt"])
    error_message = "There must be one subnet each for app, data and mgmt."
  }

  assert {
    condition     = azurerm_subnet.this["mgmt"].name == "snet-ex3-00-mgmt"
    error_message = "The mgmt subnet must be called snet-ex3-00-mgmt."
  }

  assert {
    condition     = azurerm_network_security_group.this["mgmt"].name == "nsg-ex3-00-mgmt"
    error_message = "The mgmt NSG must be called nsg-ex3-00-mgmt."
  }

  assert {
    condition     = length(azurerm_subnet_network_security_group_association.this) == 3
    error_message = "Every subnet must be linked to its NSG."
  }
}

run "rejects_bad_subnet_key" {
  command = plan

  variables {
    subnets = {
      Mgmt = { address_prefix = "10.30.0.128/26" }
    }
  }

  expect_failures = [var.subnets]
}
