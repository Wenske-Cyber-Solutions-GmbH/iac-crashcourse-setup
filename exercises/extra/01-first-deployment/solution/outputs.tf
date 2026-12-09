output "nsg_id" {
  description = "ID of the network security group."
  value       = azurerm_network_security_group.lab1.id
}

output "route_table_id" {
  description = "ID of the route table."
  value       = azurerm_route_table.lab1.id
}
