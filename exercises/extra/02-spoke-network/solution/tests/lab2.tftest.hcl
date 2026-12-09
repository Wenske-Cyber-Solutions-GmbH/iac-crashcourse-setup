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

run "creates_spoke" {
  command = apply

  # Its own ID per key, so an association to the wrong NSG would show up.
  override_resource {
    target = azurerm_subnet.this["app"]
    values = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Network/virtualNetworks/vnet-mock/subnets/snet-app"
    }
  }

  override_resource {
    target = azurerm_subnet.this["data"]
    values = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Network/virtualNetworks/vnet-mock/subnets/snet-data"
    }
  }

  override_resource {
    target = azurerm_network_security_group.this["app"]
    values = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Network/networkSecurityGroups/nsg-app"
    }
  }

  override_resource {
    target = azurerm_network_security_group.this["data"]
    values = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Network/networkSecurityGroups/nsg-data"
    }
  }

  assert {
    condition     = azurerm_virtual_network.spoke.name == "vnet-spoke-nonprod-00"
    error_message = "VNet name must be vnet-spoke-nonprod-00."
  }

  assert {
    condition     = toset(keys(azurerm_subnet.this)) == toset(["app", "data"])
    error_message = "There must be exactly the subnets app and data."
  }

  assert {
    condition     = toset(keys(azurerm_network_security_group.this)) == toset(["app", "data"])
    error_message = "There must be exactly one NSG per subnet key."
  }

  assert {
    condition = (
      azurerm_subnet_network_security_group_association.this["app"].subnet_id == azurerm_subnet.this["app"].id
      && azurerm_subnet_network_security_group_association.this["data"].subnet_id == azurerm_subnet.this["data"].id
    )
    error_message = "Each association must point at the subnet of its key."
  }

  assert {
    condition = (
      azurerm_subnet_network_security_group_association.this["app"].network_security_group_id == azurerm_network_security_group.this["app"].id
      && azurerm_subnet_network_security_group_association.this["data"].network_security_group_id == azurerm_network_security_group.this["data"].id
    )
    error_message = "Each subnet must be associated with the NSG of the same key."
  }

  assert {
    condition     = azurerm_network_security_group.this["app"].id != azurerm_network_security_group.this["data"].id
    error_message = "Test setup: the NSGs of the two keys must have different mock IDs."
  }

  assert {
    condition = (
      azurerm_subnet.this["app"].address_prefixes == tolist(["10.30.0.0/26"])
      && azurerm_subnet.this["data"].address_prefixes == tolist(["10.30.0.64/26"])
    )
    error_message = "Subnets must use the prefixes from var.subnets."
  }

  assert {
    condition = (
      azurerm_virtual_network.spoke.location == "swedencentral"
      && alltrue([for s in azurerm_network_security_group.this : s.location == "swedencentral"])
    )
    error_message = "Resources must use the location of the resource group."
  }

  assert {
    condition = (
      azurerm_virtual_network.spoke.tags == tomap({ managed_by = "opentofu", course = "iac-crash-course", participant = "00" })
      && alltrue([for s in azurerm_network_security_group.this : s.tags == tomap({ managed_by = "opentofu", course = "iac-crash-course", participant = "00" })])
    )
    error_message = "VNet and NSGs must carry the three course tags."
  }

  assert {
    condition     = toset(keys(output.subnet_ids)) == toset(["app", "data"]) && toset(keys(output.nsg_ids)) == toset(["app", "data"])
    error_message = "subnet_ids and nsg_ids must list app and data."
  }
}

run "prod_names" {
  command = plan

  variables {
    environment = "prod"
  }

  assert {
    condition     = azurerm_virtual_network.spoke.name == "vnet-spoke-prod-00"
    error_message = "VNet name must be vnet-spoke-prod-00."
  }

  assert {
    condition = (
      azurerm_subnet.this["app"].name == "snet-spoke-prod-00-app"
      && azurerm_subnet.this["data"].name == "snet-spoke-prod-00-data"
    )
    error_message = "Subnet names must be snet-spoke-prod-00-<key>."
  }

  assert {
    condition = (
      azurerm_network_security_group.this["app"].name == "nsg-spoke-prod-00-app"
      && azurerm_network_security_group.this["data"].name == "nsg-spoke-prod-00-data"
    )
    error_message = "NSG names must be nsg-spoke-prod-00-<key>."
  }
}

run "rejects_bad_address_space" {
  command = plan

  variables {
    address_space = ["10.30.0.0/33"]
  }

  expect_failures = [var.address_space]
}

run "rejects_bad_environment" {
  command = plan

  variables {
    environment = "test"
  }

  expect_failures = [var.environment]
}

run "rejects_empty_address_space" {
  command = plan

  variables {
    address_space = []
  }

  expect_failures = [var.address_space]
}

run "rejects_bad_subnet_key" {
  command = plan

  variables {
    subnets = {
      A = { address_prefix = "10.30.0.0/26" }
    }
  }

  expect_failures = [var.subnets]
}

run "rejects_bad_subnet_address_prefix" {
  command = plan

  variables {
    subnets = {
      app = { address_prefix = "10.30.0.0/33" }
    }
  }

  expect_failures = [var.subnets]
}
