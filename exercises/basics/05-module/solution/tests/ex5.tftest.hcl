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

variables {
  subscription_id     = "00000000-0000-0000-0000-000000000000"
  resource_group_name = "rg-test"
  participant         = "00"
}

run "builds_two_spokes_from_one_module" {
  command = apply

  assert {
    condition     = module.spoke_nonprod.vnet_name == "vnet-ex5-nonprod-00"
    error_message = "The nonprod network must be called vnet-ex5-nonprod-00."
  }

  assert {
    condition     = module.spoke_prod.vnet_name == "vnet-ex5-prod-00"
    error_message = "The prod network must be called vnet-ex5-prod-00."
  }
}
