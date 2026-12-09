# Runner VMs and identities; plan only. Role scopes are checked in the integration test.

run "runners" {
  command = plan

  assert {
    condition     = toset(keys(azurerm_linux_virtual_machine.runner)) == toset(["plan", "apply"])
    error_message = "Exactly two runners: plan and apply."
  }

  assert {
    condition     = azurerm_role_assignment.runner["plan"].role_definition_name == "Reader"
    error_message = "The plan identity must be Reader."
  }

  assert {
    condition     = azurerm_role_assignment.runner["apply"].role_definition_name == "Owner"
    error_message = "The apply identity must be Owner."
  }

  assert {
    condition     = alltrue([for vm in azurerm_linux_virtual_machine.runner : vm.identity[0].type == "UserAssigned"])
    error_message = "Runners must use a user-assigned identity, no system-assigned one."
  }

  assert {
    condition     = alltrue([for vm in azurerm_linux_virtual_machine.runner : vm.disk_controller_type == "NVMe"])
    error_message = "Dsv6 sizes are NVMe-only; runners must use the NVMe disk controller."
  }

  assert {
    condition     = alltrue([for nic in azurerm_network_interface.runner : nic.ip_configuration[0].public_ip_address_id == null])
    error_message = "Runners get no public IP."
  }

  assert {
    condition = alltrue([for vm in azurerm_linux_virtual_machine.runner :
      strcontains(base64decode(vm.custom_data), "gpg --batch --yes --dearmor") &&
    strcontains(base64decode(vm.custom_data), "apt-get -o DPkg::Lock::Timeout=600 install -y gitlab-runner=")])
    error_message = "Runner install must be re-runnable: gpg without prompt, apt waits for the dpkg lock."
  }

  assert {
    condition = alltrue([for vm in azurerm_linux_virtual_machine.runner :
    strcontains(base64decode(vm.custom_data), "gitlab-runner=${var.runner_version}")])
    error_message = "gitlab-runner must be installed at the pinned version."
  }

  assert {
    condition = alltrue([for vm in azurerm_linux_virtual_machine.runner :
    !strcontains(base64decode(vm.custom_data), "gitlab-runner register")])
    error_message = "Registration is manual; cloud-init must never register a runner."
  }
}
