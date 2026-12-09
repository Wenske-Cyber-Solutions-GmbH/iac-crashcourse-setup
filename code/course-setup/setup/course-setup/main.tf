# One resource group per participant, with roles and budgets.

locals {
  # Kept as a local so the test can pin the teardown safety net.
  prevent_deletion_if_contains_resources = !var.allow_destroy_with_contents

  participants = toset(var.participants)

  tags = {
    managed_by = "opentofu"
    course     = "iac-crash-course"
  }

  group_scopes = {
    for k in local.participants :
    k => "/subscriptions/${var.subscription_id}/resourceGroups/${azurerm_resource_group.participant[k].name}"
  }
}

module "naming" {
  #checkov:skip=CKV_TF_1:Registry module pinned to a version range, same as the template; commit hash pinning is not possible for registry sources.
  source  = "Azure/naming/azurerm"
  version = "~> 0.4"

  for_each = local.participants

  suffix = ["course", each.key]
}

data "azuread_service_principal" "plan" {
  display_name = var.plan_sp_display_name
}

data "azuread_service_principal" "apply" {
  display_name = var.apply_sp_display_name
}

resource "azurerm_resource_group" "participant" {
  for_each = local.participants

  name     = module.naming[each.key].resource_group.name
  location = var.location
  tags     = merge(local.tags, { participant = each.key })
}

# Roles only on the participant groups, never on the subscription.
resource "azurerm_role_assignment" "plan" {
  for_each = local.participants

  scope                = local.group_scopes[each.key]
  role_definition_name = "Reader"
  principal_id         = data.azuread_service_principal.plan.object_id
  principal_type       = "ServicePrincipal"
}

resource "azurerm_role_assignment" "apply" {
  for_each = local.participants

  scope                = local.group_scopes[each.key]
  role_definition_name = "Owner"
  principal_id         = data.azuread_service_principal.apply.object_id
  principal_type       = "ServicePrincipal"
}

# Each participant works only in their own group.
resource "azurerm_role_assignment" "participant" {
  for_each = var.participant_object_ids

  scope                = local.group_scopes[each.key]
  role_definition_name = "Contributor"
  principal_id         = each.value
  principal_type       = "User"
}

resource "azurerm_consumption_budget_resource_group" "participant" {
  for_each = local.participants

  # The naming module has no budget type, so reuse the group name.
  name              = azurerm_resource_group.participant[each.key].name
  resource_group_id = azurerm_resource_group.participant[each.key].id
  amount            = var.budget_per_group
  time_grain        = "Monthly"

  time_period {
    start_date = formatdate("YYYY-MM-01'T'00:00:00Z", plantimestamp())
  }

  notification {
    enabled        = true
    threshold      = 80
    operator       = "GreaterThan"
    threshold_type = "Actual"
    contact_emails = var.budget_contact_emails
  }

  notification {
    enabled        = true
    threshold      = 100
    operator       = "GreaterThan"
    threshold_type = "Actual"
    contact_emails = var.budget_contact_emails
  }

  lifecycle {
    # The start date is fixed at creation; later plans must not move it.
    ignore_changes = [time_period]
  }
}

# One alert over all participant groups together.
resource "azurerm_consumption_budget_subscription" "course" {
  # The naming module has no budget type; fixed name for the single budget.
  name            = "budget-course"
  subscription_id = "/subscriptions/${var.subscription_id}"
  amount          = var.budget_per_group * length(var.participants)
  time_grain      = "Monthly"

  time_period {
    start_date = formatdate("YYYY-MM-01'T'00:00:00Z", plantimestamp())
  }

  filter {
    dimension {
      name     = "ResourceGroupName"
      operator = "In"
      values   = [for k in sort(var.participants) : azurerm_resource_group.participant[k].name]
    }
  }

  notification {
    enabled        = true
    threshold      = 80
    operator       = "GreaterThan"
    threshold_type = "Actual"
    contact_emails = var.budget_contact_emails
  }

  notification {
    enabled        = true
    threshold      = 100
    operator       = "GreaterThan"
    threshold_type = "Actual"
    contact_emails = var.budget_contact_emails
  }

  lifecycle {
    ignore_changes = [time_period]
  }
}
