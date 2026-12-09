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

# Works out the resource names, for example nsg-ex2-07.
module "naming" {
  #checkov:skip=CKV_TF_1:Registry modules are pinned by version constraint; the registry source has no commit hash to pin
  source  = "Azure/naming/azurerm"
  version = "~> 0.4"
  suffix  = ["ex2", var.participant]
}

locals {
  tags = {
    managed_by  = "opentofu"
    course      = "iac-crash-course"
    participant = var.participant
    owner       = "course-07"
  }
}

# The resource group already exists. OpenTofu only reads it.
data "azurerm_resource_group" "lab" {
  name = var.resource_group_name
}

resource "azurerm_network_security_group" "ex2" {
  name                = module.naming.network_security_group.name
  location            = data.azurerm_resource_group.lab.location
  resource_group_name = data.azurerm_resource_group.lab.name

  tags = local.tags
}

resource "azurerm_route_table" "ex2" {
  name                = module.naming.route_table.name
  location            = data.azurerm_resource_group.lab.location
  resource_group_name = data.azurerm_resource_group.lab.name

  tags = local.tags
}
