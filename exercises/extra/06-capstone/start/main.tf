locals {
  tags = {
    managed_by  = "opentofu"
    course      = "iac-crash-course"
    participant = local.participant
  }
}

# The capstone creates no resource group: the participant's group already exists.
data "azurerm_resource_group" "lab" {
  name = local.resource_group_name
}

# "cap" keeps the names apart from the Lab 4 spokes in the same resource group.
module "spoke" {
  source   = "./modules/spoke"
  for_each = var.spokes

  name_suffix         = ["cap", "spoke", each.key, local.participant]
  resource_group_name = data.azurerm_resource_group.lab.name
  location            = data.azurerm_resource_group.lab.location
  address_space       = each.value.address_space
  subnets             = each.value.subnets
  tags                = local.tags
}

# TODO MR 1: variable "hub_address_space" (default 10.50.0.0/24) and the hub VNet, module "naming_hub" with suffix ["cap", "hub", local.participant].
# TODO MR 2: peering hub -> spoke and spoke -> hub, one pair per spoke.
# TODO MR 3: variable "dns_zone_name" (default course.internal), the private DNS zone and one link per VNet (hub, nonprod, prod).
