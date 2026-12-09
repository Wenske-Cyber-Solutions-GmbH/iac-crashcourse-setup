locals {
  tags = {
    project     = var.project
    environment = var.environment
    managed_by  = "terraform"
    purpose     = "iac-course-test"
  }

  # One VM and identity per runner, so plan jobs never get apply rights.
  runners = {
    plan = {
      role = "Reader"
    }
    apply = {
      role = "Owner"
    }
  }
}

resource "azurerm_resource_group" "main" {
  name     = module.naming.resource_group.name
  location = var.location
  tags     = local.tags
}

resource "azurerm_resource_group" "lab" {
  name     = module.naming_lab.resource_group.name
  location = var.location
  tags     = local.tags
}
