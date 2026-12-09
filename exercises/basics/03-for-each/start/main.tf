terraform {
  required_version = ">= 1.9.0, < 2.0.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.81"
    }
  }
}

provider "azurerm" {
  features {}

  subscription_id = var.subscription_id

  # Participants may not register resource providers on the subscription.
  resource_provider_registrations = "none"
}

# Works out the resource names, for example vnet-ex3-07.
module "naming" {
  #checkov:skip=CKV_TF_1:Registry modules are pinned by version constraint; the registry source has no commit hash to pin
  source  = "Azure/naming/azurerm"
  version = "~> 0.4"
  suffix  = ["ex3", var.participant]
}

locals {
  tags = {
    managed_by  = "opentofu"
    course      = "iac-crash-course"
    participant = var.participant
  }
}

# The resource group already exists. OpenTofu only reads it.
data "azurerm_resource_group" "lab" {
  name = var.resource_group_name
}

resource "azurerm_virtual_network" "this" {
  name                = module.naming.virtual_network.name
  location            = data.azurerm_resource_group.lab.location
  resource_group_name = data.azurerm_resource_group.lab.name
  address_space       = ["10.30.0.0/24"]

  tags = local.tags
}

# One subnet per entry of var.subnets, for example azurerm_subnet.this["app"].
resource "azurerm_subnet" "this" {
  for_each = var.subnets

  # The key at the end tells the subnets apart: snet-ex3-07-app.
  name                 = "${module.naming.subnet.name}-${each.key}"
  resource_group_name  = data.azurerm_resource_group.lab.name
  virtual_network_name = azurerm_virtual_network.this.name
  address_prefixes     = [each.value.address_prefix]
}

# One NSG per subnet, with the default rules only.
resource "azurerm_network_security_group" "this" {
  for_each = var.subnets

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
