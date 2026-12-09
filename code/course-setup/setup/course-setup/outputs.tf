output "participant_resource_groups" {
  description = "Participant number to resource group name; read by the later course steps."
  value       = { for k, rg in azurerm_resource_group.participant : k => rg.name }
}
