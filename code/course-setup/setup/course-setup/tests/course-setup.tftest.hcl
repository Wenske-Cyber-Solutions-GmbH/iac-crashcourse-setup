# Fully mocked: nothing is created in Azure or Entra.

mock_provider "azurerm" {
  mock_resource "azurerm_resource_group" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-mock"
    }
  }
}

mock_provider "azuread" {
  mock_data "azuread_service_principal" {
    defaults = {
      object_id = "00000000-0000-0000-0000-0000000000a1"
      client_id = "00000000-0000-0000-0000-0000000000a2"
    }
  }
}

variables {
  subscription_id = "00000000-0000-0000-0000-000000000000"
  participants    = ["00", "01"]
  participant_object_ids = {
    "01" = "11111111-1111-1111-1111-111111111111"
  }
  budget_per_group      = 10
  budget_contact_emails = ["<contact@example.com>"]
  plan_sp_display_name  = "sp-course-plan"
  apply_sp_display_name = "sp-course-apply"
}

run "groups_roles_budgets" {
  command = apply

  # Distinct principals so a swapped role would be noticed.
  override_data {
    target = data.azuread_service_principal.plan
    values = {
      object_id = "00000000-0000-0000-0000-0000000000b1"
    }
  }

  override_data {
    target = data.azuread_service_principal.apply
    values = {
      object_id = "00000000-0000-0000-0000-0000000000b2"
    }
  }

  assert {
    condition     = toset(keys(azurerm_resource_group.participant)) == toset(["00", "01"]) && azurerm_resource_group.participant["00"].name == "rg-course-00" && azurerm_resource_group.participant["01"].name == "rg-course-01"
    error_message = "One resource group rg-course-<nn> per participant."
  }

  assert {
    condition     = alltrue([for k in ["00", "01"] : azurerm_resource_group.participant[k].tags["participant"] == k && azurerm_resource_group.participant[k].tags["managed_by"] == "opentofu" && azurerm_resource_group.participant[k].tags["course"] == "iac-crash-course"])
    error_message = "Groups carry the course tags."
  }

  assert {
    condition     = output.participant_resource_groups == { "00" = "rg-course-00", "01" = "rg-course-01" }
    error_message = "Output maps participant number to group name."
  }

  assert {
    condition = alltrue([
      for k in ["00", "01"] :
      azurerm_role_assignment.plan[k].role_definition_name == "Reader"
      && azurerm_role_assignment.plan[k].principal_id == "00000000-0000-0000-0000-0000000000b1"
      && azurerm_role_assignment.plan[k].principal_type == "ServicePrincipal"
      && azurerm_role_assignment.plan[k].scope == "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-course-${k}"
    ])
    error_message = "Plan SP is Reader on each participant group."
  }

  assert {
    condition = alltrue([
      for k in ["00", "01"] :
      azurerm_role_assignment.apply[k].role_definition_name == "Owner"
      && azurerm_role_assignment.apply[k].principal_id == "00000000-0000-0000-0000-0000000000b2"
      && azurerm_role_assignment.apply[k].principal_type == "ServicePrincipal"
      && azurerm_role_assignment.apply[k].scope == "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-course-${k}"
    ])
    error_message = "Apply SP is Owner on each participant group."
  }

  assert {
    condition     = toset(keys(azurerm_role_assignment.participant)) == toset(["01"]) && azurerm_role_assignment.participant["01"].role_definition_name == "Contributor" && azurerm_role_assignment.participant["01"].principal_id == "11111111-1111-1111-1111-111111111111" && azurerm_role_assignment.participant["01"].principal_type == "User" && azurerm_role_assignment.participant["01"].scope == "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-course-01"
    error_message = "Participant 01 is Contributor on rg-course-01 only; participant 00 gets no role."
  }

  assert {
    condition     = alltrue([for r in concat(values(azurerm_role_assignment.plan), values(azurerm_role_assignment.apply), values(azurerm_role_assignment.participant)) : can(regex("/resourceGroups/rg-course-[0-9]{2}$", r.scope))])
    error_message = "No role assignment at subscription scope."
  }

  assert {
    condition     = toset(keys(azurerm_consumption_budget_resource_group.participant)) == toset(["00", "01"]) && alltrue([for b in azurerm_consumption_budget_resource_group.participant : b.amount == 10])
    error_message = "One budget per group with budget_per_group as amount."
  }

  assert {
    condition     = azurerm_consumption_budget_subscription.course.amount == 20 && toset(flatten([for d in one(azurerm_consumption_budget_subscription.course.filter).dimension : tolist(d.values)])) == toset(["rg-course-00", "rg-course-01"])
    error_message = "One subscription budget over the sum, filtered to the participant groups."
  }
}

run "rejects_bad_participant_number" {
  command = plan

  variables {
    participants           = ["1"]
    participant_object_ids = {}
  }

  expect_failures = [var.participants]
}

run "rejects_unknown_object_id_key" {
  command = plan

  variables {
    participant_object_ids = {
      "02" = "11111111-1111-1111-1111-111111111111"
    }
  }

  expect_failures = [var.participant_object_ids]
}

run "rejects_budget_without_contacts" {
  command = plan

  variables {
    budget_contact_emails = []
  }

  expect_failures = [var.budget_contact_emails]
}

run "rejects_duplicate_object_id" {
  command = plan

  variables {
    participants = ["00", "01", "02"]
    participant_object_ids = {
      "01" = "11111111-1111-1111-1111-111111111111"
      "02" = "11111111-1111-1111-1111-111111111111"
    }
  }

  expect_failures = [var.participant_object_ids]
}

# Teardown safety net: groups with contents are protected by default.
run "destroy_protection_on_by_default" {
  command = plan

  assert {
    condition     = local.prevent_deletion_if_contains_resources == true
    error_message = "By default a group that still contains resources must not be deletable."
  }
}

run "destroy_protection_off_only_when_allowed" {
  command = plan

  variables {
    allow_destroy_with_contents = true
  }

  assert {
    condition     = local.prevent_deletion_if_contains_resources == false
    error_message = "allow_destroy_with_contents = true must lift the protection."
  }
}
