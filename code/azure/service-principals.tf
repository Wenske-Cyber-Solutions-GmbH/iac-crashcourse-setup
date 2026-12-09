# One app per runner role; only the public certificate ever comes through here.

data "azuread_client_config" "current" {}

resource "azuread_application" "runner" {
  for_each = var.runner_sp_certificates

  display_name = "sp-${var.project}-${var.environment}-${each.key}"
  owners       = [data.azuread_client_config.current.object_id]
}

resource "azuread_service_principal" "runner" {
  for_each = var.runner_sp_certificates

  client_id = azuread_application.runner[each.key].client_id
  owners    = [data.azuread_client_config.current.object_id]
}

resource "azuread_application_certificate" "runner" {
  for_each = var.runner_sp_certificates

  application_id = azuread_application.runner[each.key].id
  type           = "AsymmetricX509Cert"
  value          = each.value
}

# Same roles as the managed identities, only on the lab resource group.
resource "azurerm_role_assignment" "runner_sp" {
  for_each = var.runner_sp_certificates

  scope                = azurerm_resource_group.lab.id
  role_definition_name = local.runners[each.key].role
  principal_id         = azuread_service_principal.runner[each.key].object_id
  principal_type       = "ServicePrincipal"
}
