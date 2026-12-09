mock_provider "azurerm" {
  mock_data "azurerm_resource_group" {
    defaults = {
      location = "swedencentral"
    }
  }

  # Well-formed IDs, a different one per instance, so the outputs can be checked per key.
  override_resource {
    target = module.spoke["nonprod"].azurerm_virtual_network.this
    values = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Network/virtualNetworks/vnet-nonprod"
    }
  }

  override_resource {
    target = module.spoke["prod"].azurerm_virtual_network.this
    values = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Network/virtualNetworks/vnet-prod"
    }
  }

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

run "two_spokes" {
  command = apply

  assert {
    condition     = toset(keys(module.spoke)) == toset(["nonprod", "prod"])
    error_message = "There must be exactly the spokes nonprod and prod."
  }

  # The nonprod name must match Labs 2 and 3, or the moved blocks would replace it.
  assert {
    condition     = module.spoke["nonprod"].vnet_name == "vnet-spoke-nonprod-00"
    error_message = "nonprod VNet must keep the name vnet-spoke-nonprod-00."
  }

  assert {
    condition     = module.spoke["prod"].vnet_name == "vnet-spoke-prod-00"
    error_message = "prod VNet must be named vnet-spoke-prod-00."
  }

  assert {
    condition     = var.spokes["prod"].address_space == tolist(["10.31.0.0/24"]) && var.spokes["nonprod"].address_space == tolist(["10.30.0.0/24"])
    error_message = "Defaults must be 10.30.0.0/24 for nonprod and 10.31.0.0/24 for prod."
  }

  assert {
    condition     = module.spoke["nonprod"].vnet_id != module.spoke["prod"].vnet_id
    error_message = "Each spoke must expose its own vnet_id."
  }

  assert {
    condition = (
      toset(keys(module.spoke["nonprod"].subnet_ids)) == toset(["app", "data"])
      && toset(keys(module.spoke["prod"].subnet_ids)) == toset(["app", "data"])
      && toset(keys(module.spoke["prod"].nsg_ids)) == toset(["app", "data"])
      && toset(keys(module.spoke["nonprod"].association_ids)) == toset(["app", "data"])
      && toset(keys(module.spoke["prod"].association_ids)) == toset(["app", "data"])
    )
    error_message = "Every spoke must have subnets, NSGs and associations per subnet key (app, data)."
  }

  assert {
    condition     = toset(keys(output.spokes)) == toset(["nonprod", "prod"]) && output.spokes["prod"].vnet_id == module.spoke["prod"].vnet_id
    error_message = "The root output spokes must expose the module outputs per spoke."
  }
}

# The module on its own, called directly with its own inputs.
run "module_alone" {
  command = apply

  module {
    source = "./modules/spoke"
  }

  variables {
    name_suffix         = ["spoke", "nonprod", "00"]
    resource_group_name = "rg-test"
    location            = "swedencentral"
    address_space       = ["10.30.0.0/24"]
    subnets = {
      app  = { address_prefix = "10.30.0.0/26" }
      data = { address_prefix = "10.30.0.64/26" }
    }
    tags = {
      managed_by  = "opentofu"
      course      = "iac-crash-course"
      participant = "00"
    }
  }

  # Distinct IDs per instance, so that crossed references would be visible.
  override_resource {
    target = azurerm_subnet.this["app"]
    values = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Network/virtualNetworks/vnet-mock/subnets/snet-app"
    }
  }

  override_resource {
    target = azurerm_network_security_group.this["app"]
    values = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Network/networkSecurityGroups/nsg-app"
    }
  }

  override_resource {
    target = azurerm_subnet.this["data"]
    values = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Network/virtualNetworks/vnet-mock/subnets/snet-data"
    }
  }

  override_resource {
    target = azurerm_network_security_group.this["data"]
    values = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Network/networkSecurityGroups/nsg-data"
    }
  }

  # Same names as Lab 3, so that the moved blocks do not replace anything.
  assert {
    condition     = azurerm_virtual_network.this.name == "vnet-spoke-nonprod-00"
    error_message = "The VNet name must come from name_suffix."
  }

  assert {
    condition = (
      azurerm_subnet.this["app"].name == "snet-spoke-nonprod-00-app"
      && azurerm_network_security_group.this["data"].name == "nsg-spoke-nonprod-00-data"
    )
    error_message = "Subnet and NSG names must keep the Lab 2 names."
  }

  assert {
    condition     = azurerm_virtual_network.this.tags == tomap({ managed_by = "opentofu", course = "iac-crash-course", participant = "00" })
    error_message = "Tags must be set on the VNet."
  }

  assert {
    condition = (
      toset(keys(azurerm_subnet_network_security_group_association.this)) == toset(["app", "data"])
      && toset(keys(output.subnet_ids)) == toset(["app", "data"])
      && toset(keys(output.nsg_ids)) == toset(["app", "data"])
    )
    error_message = "Subnets, NSGs, associations and the outputs must be keyed by subnet key."
  }

  assert {
    condition     = output.vnet_id == azurerm_virtual_network.this.id && output.vnet_name == azurerm_virtual_network.this.name
    error_message = "vnet_id and vnet_name must describe the VNet."
  }

  assert {
    condition = alltrue([
      for key in ["app", "data"] : (
        azurerm_subnet_network_security_group_association.this[key].subnet_id == azurerm_subnet.this[key].id
        && azurerm_subnet_network_security_group_association.this[key].network_security_group_id == azurerm_network_security_group.this[key].id
      )
    ])
    error_message = "Every association must connect the subnet and the NSG of its own key."
  }
}
