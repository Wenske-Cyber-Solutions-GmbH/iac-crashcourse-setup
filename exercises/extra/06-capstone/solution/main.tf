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

module "naming_hub" {
  #checkov:skip=CKV_TF_1:Registry modules are pinned by version constraint; the registry source has no commit hash to pin
  source  = "Azure/naming/azurerm"
  version = "~> 0.4"
  suffix  = ["cap", "hub", local.participant]
}

# The hub is a plain VNet without subnets: the exercise is about the connections.
resource "azurerm_virtual_network" "hub" {
  name                = module.naming_hub.virtual_network.name
  location            = data.azurerm_resource_group.lab.location
  resource_group_name = data.azurerm_resource_group.lab.name
  address_space       = var.hub_address_space

  tags = local.tags
}

# One peering per direction; without both sides no traffic flows.
module "naming_peering_out" {
  #checkov:skip=CKV_TF_1:Registry modules are pinned by version constraint; the registry source has no commit hash to pin
  source   = "Azure/naming/azurerm"
  version  = "~> 0.4"
  for_each = module.spoke

  suffix = ["cap", "hub", "to", each.key, local.participant]
}

module "naming_peering_in" {
  #checkov:skip=CKV_TF_1:Registry modules are pinned by version constraint; the registry source has no commit hash to pin
  source   = "Azure/naming/azurerm"
  version  = "~> 0.4"
  for_each = module.spoke

  suffix = ["cap", each.key, "to", "hub", local.participant]
}

resource "azurerm_virtual_network_peering" "hub_to_spoke" {
  for_each = module.spoke

  name                      = module.naming_peering_out[each.key].virtual_network_peering.name
  resource_group_name       = data.azurerm_resource_group.lab.name
  virtual_network_name      = azurerm_virtual_network.hub.name
  remote_virtual_network_id = each.value.vnet_id

  allow_virtual_network_access = true
  allow_forwarded_traffic      = false
}

resource "azurerm_virtual_network_peering" "spoke_to_hub" {
  for_each = module.spoke

  name                      = module.naming_peering_in[each.key].virtual_network_peering.name
  resource_group_name       = data.azurerm_resource_group.lab.name
  virtual_network_name      = each.value.vnet_name
  remote_virtual_network_id = azurerm_virtual_network.hub.id

  allow_virtual_network_access = true
  allow_forwarded_traffic      = false
}

# The zone name is a DNS name people look up, so it comes from a variable.
resource "azurerm_private_dns_zone" "lab" {
  name                = var.dns_zone_name
  resource_group_name = data.azurerm_resource_group.lab.name

  tags = local.tags
}

locals {
  # Hub and both spokes, keyed by a stable name (hub, nonprod, prod).
  linked_vnets = merge(
    { hub = { name = azurerm_virtual_network.hub.name, id = azurerm_virtual_network.hub.id } },
    { for key, spoke in module.spoke : key => { name = spoke.vnet_name, id = spoke.vnet_id } },
  )
}

# One link per VNet, named "link-" plus the VNet name.
resource "azurerm_private_dns_zone_virtual_network_link" "lab" {
  for_each = local.linked_vnets

  name                  = "link-${each.value.name}"
  resource_group_name   = data.azurerm_resource_group.lab.name
  private_dns_zone_name = azurerm_private_dns_zone.lab.name
  virtual_network_id    = each.value.id
  registration_enabled  = false

  tags = local.tags
}
