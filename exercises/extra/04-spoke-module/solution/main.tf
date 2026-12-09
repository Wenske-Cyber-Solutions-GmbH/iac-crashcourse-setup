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

# One spoke per entry of var.spokes; the nonprod names stay the same as in Lab 3.
module "spoke" {
  source   = "./modules/spoke"
  for_each = var.spokes

  name_suffix         = ["spoke", each.key, var.participant]
  resource_group_name = data.azurerm_resource_group.lab.name
  location            = data.azurerm_resource_group.lab.location
  address_space       = each.value.address_space
  subnets             = each.value.subnets
  tags                = local.tags
}
