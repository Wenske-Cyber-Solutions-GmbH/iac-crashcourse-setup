module "naming" {
  #checkov:skip=CKV_TF_1:Registry modules are pinned by version constraint; the registry source has no commit hash to pin
  source  = "Azure/naming/azurerm"
  version = "~> 0.4"
  suffix  = ["spoke", var.environment, var.participant]
}

locals {
  tags = {
    managed_by  = "opentofu"
    course      = "iac-crash-course"
    participant = var.participant
  }
}

# The lab creates no resource group: the participant's group already exists.
data "azurerm_resource_group" "lab" {
  name = var.resource_group_name
}

# Renamed from azurerm_virtual_network.spoke in Lab 2; the moved block keeps the VNet.
moved {
  from = azurerm_virtual_network.spoke
  to   = azurerm_virtual_network.this
}

resource "azurerm_virtual_network" "this" {
  name                = module.naming.virtual_network.name
  location            = data.azurerm_resource_group.lab.location
  resource_group_name = data.azurerm_resource_group.lab.name
  address_space       = var.address_space

  tags = local.tags
}

# One subnet per entry of var.subnets, for example azurerm_subnet.this["app"].
resource "azurerm_subnet" "this" {
  for_each = var.subnets

  # Module name plus "-<key>", so the subnets get different names.
  name                 = "${module.naming.subnet.name}-${each.key}"
  resource_group_name  = data.azurerm_resource_group.lab.name
  virtual_network_name = azurerm_virtual_network.this.name
  address_prefixes     = [each.value.address_prefix]
}

# No custom rules: the default rules already block inbound internet traffic.
resource "azurerm_network_security_group" "this" {
  for_each = var.subnets

  # Same pattern as for the subnets: module name plus "-<key>".
  name                = "${module.naming.network_security_group.name}-${each.key}"
  location            = data.azurerm_resource_group.lab.location
  resource_group_name = data.azurerm_resource_group.lab.name

  tags = local.tags
}

resource "azurerm_subnet_network_security_group_association" "this" {
  for_each = var.subnets

  subnet_id                 = azurerm_subnet.this[each.key].id
  network_security_group_id = azurerm_network_security_group.this[each.key].id
}
