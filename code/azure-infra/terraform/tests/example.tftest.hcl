mock_provider "azurerm" {
  # The provider checks resource IDs, so the mocked IDs must be well-formed.
  mock_resource "azurerm_subnet" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Network/virtualNetworks/vnet-test/subnets/snet-test"
    }
  }

  mock_resource "azurerm_network_security_group" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Network/networkSecurityGroups/nsg-test"
    }
  }

  mock_data "azurerm_resource_group" {
    defaults = {
      location = "germanywestcentral"
    }
  }
}

variables {
  subscription_id     = "00000000-0000-0000-0000-000000000000"
  resource_group_name = "rg-test"
}

run "creates_vnet_subnet_and_nsg" {
  command = apply

  assert {
    condition     = startswith(azurerm_virtual_network.main.name, "vnet-")
    error_message = "Virtual network name must start with vnet-."
  }

  assert {
    condition     = startswith(azurerm_subnet.main.name, "snet-")
    error_message = "Subnet name must start with snet-."
  }

  assert {
    condition     = startswith(azurerm_network_security_group.main.name, "nsg-")
    error_message = "NSG name must start with nsg-."
  }

  assert {
    condition     = azurerm_subnet_network_security_group_association.main.network_security_group_id == azurerm_network_security_group.main.id
    error_message = "The subnet association must point at the NSG."
  }

  assert {
    condition     = azurerm_subnet_network_security_group_association.main.subnet_id == azurerm_subnet.main.id
    error_message = "The subnet association must point at the subnet."
  }

  assert {
    condition = (
      azurerm_virtual_network.main.tags["managed_by"] == "opentofu"
      && azurerm_network_security_group.main.tags["managed_by"] == "opentofu"
    )
    error_message = "Taggable resources must carry managed_by = opentofu."
  }

  assert {
    condition = (
      azurerm_virtual_network.main.location == "germanywestcentral"
      && azurerm_network_security_group.main.location == "germanywestcentral"
    )
    error_message = "Resources must use the location of the resource group."
  }

  assert {
    condition = (
      azurerm_virtual_network.main.resource_group_name == "rg-test"
      && azurerm_subnet.main.resource_group_name == "rg-test"
      && azurerm_network_security_group.main.resource_group_name == "rg-test"
    )
    error_message = "Resources must land in the given resource group."
  }
}

run "rejects_bad_subscription_id" {
  command = plan

  variables {
    subscription_id = "not-a-guid"
  }

  expect_failures = [var.subscription_id]
}

run "rejects_bad_address_space" {
  command = plan

  variables {
    address_space = ["10.20.0.0/33"]
  }

  expect_failures = [var.address_space]
}
