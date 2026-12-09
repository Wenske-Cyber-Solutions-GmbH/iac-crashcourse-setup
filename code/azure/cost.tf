# VMs stop every evening and a budget alerts on both resource groups.

locals {
  shutdown_vms = merge(
    { for vm in azurerm_linux_virtual_machine.gitlab : "gitlab" => vm.id },
    { for k, vm in azurerm_linux_virtual_machine.runner : "runner-${k}" => vm.id },
  )

  budget_groups = {
    main = azurerm_resource_group.main
    lab  = azurerm_resource_group.lab
  }
}

resource "azurerm_dev_test_global_vm_shutdown_schedule" "vm" {
  for_each = local.shutdown_vms

  virtual_machine_id    = each.value
  location              = var.location
  enabled               = true
  daily_recurrence_time = var.shutdown_time
  timezone              = var.shutdown_timezone
  tags                  = local.tags

  notification_settings {
    enabled = false
  }
}

resource "azurerm_consumption_budget_resource_group" "rg" {
  for_each = local.budget_groups

  # The naming module has no budget type, so we reuse the group name.
  name              = each.value.name
  resource_group_id = each.value.id
  amount            = var.budget_amount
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
