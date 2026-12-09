# Integration test: deploys the whole stack into the sandbox, checks the
# values Azure assigns, then destroys everything again.
# Needs Microsoft.Compute and Microsoft.DevTestLab registered (README).
# Run: terraform test -test-directory=tests/integration -var-file=<test.tfvars>
# The default `terraform test` run never picks this file up.

run "deployed_stack" {
  command = apply

  assert {
    condition     = alltrue([for ra in azurerm_role_assignment.runner : lower(ra.scope) == lower(azurerm_resource_group.lab.id)])
    error_message = "Runner roles must be scoped to the lab resource group only."
  }

  assert {
    condition = alltrue([for k, vm in azurerm_linux_virtual_machine.runner :
    [for i in vm.identity[0].identity_ids : lower(i)] == [lower(azurerm_user_assigned_identity.runner[k].id)]])
    error_message = "Each runner VM must carry exactly its own identity."
  }

  assert {
    condition     = azurerm_network_security_rule.gitlab_from_runners.source_address_prefix == "${azurerm_public_ip.nat.ip_address}/32"
    error_message = "GitLab must allow 443 only from the runners' NAT IP."
  }

  assert {
    condition     = lower(azurerm_subnet_nat_gateway_association.runners.subnet_id) == lower(azurerm_subnet.runners.id)
    error_message = "The NAT gateway must serve the runner subnet."
  }

  assert {
    condition     = azurerm_public_ip.gitlab.fqdn == "${var.dns_label}.${var.location}.cloudapp.azure.com"
    error_message = "The public FQDN must match external_url."
  }

  assert {
    condition     = lower(azurerm_virtual_machine_data_disk_attachment.gitlab_data.virtual_machine_id) == lower(azurerm_linux_virtual_machine.gitlab.id)
    error_message = "The data disk must be attached to the GitLab VM."
  }
}
