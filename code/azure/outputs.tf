output "gitlab_url" {
  description = "GitLab web address; null without a GitLab server (create_gitlab = false)."
  value       = var.create_gitlab ? "https://${local.gitlab_fqdn}" : null
}

output "gitlab_ssh" {
  description = "SSH command for the GitLab VM (from admin_cidrs only)."
  value       = var.create_gitlab ? "ssh azureuser@${local.gitlab_fqdn}" : null
}

output "main_resource_group_name" {
  description = "Resource group with GitLab, runners and network."
  value       = azurerm_resource_group.main.name
}

output "lab_resource_group_name" {
  description = "Resource group the runner identities may read (plan) or change (apply)."
  value       = azurerm_resource_group.lab.name
}

output "gitlab_vm_name" {
  description = "Name of the GitLab VM, for az vm run-command."
  value       = one(azurerm_linux_virtual_machine.gitlab[*].name)
}

output "runner_vm_names" {
  description = "Runner VM names by role, for az vm run-command."
  value       = { for k, vm in azurerm_linux_virtual_machine.runner : k => vm.name }
}

output "runner_identity_names" {
  description = "Names of the runner identities by role; also the display names of their service principals."
  value       = { for k, id in azurerm_user_assigned_identity.runner : k => id.name }
}

output "runner_identity_client_ids" {
  description = "Client IDs of the runner identities (not secret; for reference)."
  value       = { for k, id in azurerm_user_assigned_identity.runner : k => id.client_id }
}

output "nat_public_ip" {
  description = "Egress IP of the runners."
  value       = azurerm_public_ip.nat.ip_address
}

output "runner_sp_client_ids" {
  description = "Application (client) IDs of the runner service principals by role (not secret)."
  value       = { for k, app in azuread_application.runner : k => app.client_id }
}
