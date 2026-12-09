terraform {
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.81"
    }
  }
}

module "naming" {
  #checkov:skip=CKV_TF_1:Registry modules are pinned by version constraint; the registry source has no commit hash to pin
  source  = "Azure/naming/azurerm"
  version = "~> 0.4"
  suffix  = var.name_suffix
}

resource "azurerm_virtual_network" "this" {
  name                = module.naming.virtual_network.name
  location            = var.location
  resource_group_name = var.resource_group_name
  address_space       = var.address_space

  tags = var.tags
}

# One subnet per entry of var.subnets, for example azurerm_subnet.this["app"].
resource "azurerm_subnet" "this" {
  for_each = var.subnets

  # Module name plus "-<key>", so the subnets get different names.
  name                 = "${module.naming.subnet.name}-${each.key}"
  resource_group_name  = var.resource_group_name
  virtual_network_name = azurerm_virtual_network.this.name
  address_prefixes     = [each.value.address_prefix]
}

# No custom rules: the default rules already block inbound internet traffic.
resource "azurerm_network_security_group" "this" {
  for_each = var.subnets

  name                = "${module.naming.network_security_group.name}-${each.key}"
  location            = var.location
  resource_group_name = var.resource_group_name

  tags = var.tags
}

resource "azurerm_subnet_network_security_group_association" "this" {
  for_each = var.subnets

  subnet_id                 = azurerm_subnet.this[each.key].id
  network_security_group_id = azurerm_network_security_group.this[each.key].id
}
