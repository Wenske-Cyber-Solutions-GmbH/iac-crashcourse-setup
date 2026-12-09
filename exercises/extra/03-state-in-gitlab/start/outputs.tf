output "vnet_id" {
  description = "ID of the spoke virtual network."
  value       = azurerm_virtual_network.spoke.id
}

output "subnet_ids" {
  description = "IDs of the subnets, by subnet key."
  value       = { for key, subnet in azurerm_subnet.this : key => subnet.id }
}

output "nsg_ids" {
  description = "IDs of the network security groups, by subnet key."
  value       = { for key, nsg in azurerm_network_security_group.this : key => nsg.id }
}
