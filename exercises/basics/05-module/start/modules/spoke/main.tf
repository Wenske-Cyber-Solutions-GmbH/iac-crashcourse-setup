terraform {
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.81"
    }
  }
}

# Works out the resource names, for example vnet-ex5-nonprod-07.
module "naming" {
  #checkov:skip=CKV_TF_1:Registry modules are pinned by version constraint; the registry source has no commit hash to pin
  source  = "Azure/naming/azurerm"
  version = "~> 0.4"
  suffix  = ["ex5", var.environment, var.participant]
}

locals {
  tags = {
    managed_by  = "opentofu"
    course      = "iac-crash-course"
    participant = var.participant
    environment = var.environment
  }

  # 10.30.0.0/24 gives 10.30.0.0/26 for app and 10.30.0.64/26 for data.
  subnets = {
    app  = cidrsubnet(var.address_space[0], 2, 0)
    data = cidrsubnet(var.address_space[0], 2, 1)
  }
}

# The resource group already exists. The module only reads it.
data "azurerm_resource_group" "this" {
  name = var.resource_group_name
}

resource "azurerm_virtual_network" "this" {
  name                = module.naming.virtual_network.name
  location            = data.azurerm_resource_group.this.location
  resource_group_name = data.azurerm_resource_group.this.name
  address_space       = var.address_space

  tags = local.tags
}

resource "azurerm_subnet" "this" {
  for_each = local.subnets

  name                 = "${module.naming.subnet.name}-${each.key}"
  resource_group_name  = data.azurerm_resource_group.this.name
  virtual_network_name = azurerm_virtual_network.this.name
  address_prefixes     = [each.value]
}

# One NSG per subnet, with the default rules only.
resource "azurerm_network_security_group" "this" {
  for_each = local.subnets

  name                = "${module.naming.network_security_group.name}-${each.key}"
  location            = data.azurerm_resource_group.this.location
  resource_group_name = data.azurerm_resource_group.this.name

  tags = local.tags
}

resource "azurerm_subnet_network_security_group_association" "this" {
  for_each = local.subnets

  subnet_id                 = azurerm_subnet.this[each.key].id
  network_security_group_id = azurerm_network_security_group.this[each.key].id
}
