# Cost control; plan only, creates nothing.

run "cost_controls" {
  command = plan

  assert {
    condition     = toset(keys(azurerm_dev_test_global_vm_shutdown_schedule.vm)) == toset(["gitlab", "runner-plan", "runner-apply"])
    error_message = "All three VMs need an auto-shutdown schedule."
  }

  assert {
    condition     = alltrue([for s in azurerm_dev_test_global_vm_shutdown_schedule.vm : s.enabled && s.daily_recurrence_time == var.shutdown_time])
    error_message = "Schedules must be enabled at shutdown_time."
  }

  assert {
    condition     = toset(keys(azurerm_consumption_budget_resource_group.rg)) == toset(["main", "lab"])
    error_message = "Budgets for the main and the lab resource group."
  }

  assert {
    condition     = alltrue([for b in azurerm_consumption_budget_resource_group.rg : b.amount == var.budget_amount])
    error_message = "Budget amount must come from budget_amount."
  }
}

run "rejects_budget_without_recipient" {
  command = plan

  variables {
    budget_contact_emails = []
  }

  expect_failures = [var.budget_contact_emails]
}

run "rejects_non_positive_budget" {
  command = plan

  variables {
    budget_amount = 0
  }

  expect_failures = [var.budget_amount]
}
