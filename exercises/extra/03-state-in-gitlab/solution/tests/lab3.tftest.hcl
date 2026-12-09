mock_provider "azurerm" {
  mock_data "azurerm_resource_group" {
    defaults = {
      location = "swedencentral"
    }
  }

  # Well-formed IDs: the provider parses them when resources reference each other.
  mock_resource "azurerm_virtual_network" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Network/virtualNetworks/vnet-mock"
    }
  }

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

# Lab 4 migrates from these addresses, so only the VNet may be renamed.
run "same_resources_after_rename" {
  command = plan

  assert {
    condition     = azurerm_virtual_network.this.name == "vnet-spoke-nonprod-00"
    error_message = "VNet must be azurerm_virtual_network.this with the name vnet-spoke-nonprod-00."
  }

  assert {
    condition     = toset(keys(azurerm_subnet.this)) == toset(["app", "data"])
    error_message = "There must be exactly the subnets app and data."
  }

  assert {
    condition     = toset(keys(azurerm_network_security_group.this)) == toset(["app", "data"])
    error_message = "There must be exactly the NSGs app and data."
  }

  assert {
    condition     = toset(keys(azurerm_subnet_network_security_group_association.this)) == toset(["app", "data"])
    error_message = "There must be exactly the associations app and data."
  }

  assert {
    condition = (
      azurerm_subnet.this["app"].name == "snet-spoke-nonprod-00-app"
      && azurerm_network_security_group.this["data"].name == "nsg-spoke-nonprod-00-data"
    )
    error_message = "Subnet and NSG names must keep the Lab 2 names."
  }
}
