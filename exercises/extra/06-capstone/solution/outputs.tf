output "hub_vnet_id" {
  description = "ID of the hub virtual network."
  value       = azurerm_virtual_network.hub.id
}

output "spokes" {
  description = "IDs of the spoke networks by environment: vnet_id, subnet_ids and nsg_ids."
  value = {
    for key, spoke in module.spoke : key => {
      vnet_id    = spoke.vnet_id
      subnet_ids = spoke.subnet_ids
      nsg_ids    = spoke.nsg_ids
    }
  }
}

output "private_dns_zone_id" {
  description = "ID of the private DNS zone linked to the hub and both spokes."
  value       = azurerm_private_dns_zone.lab.id
}
