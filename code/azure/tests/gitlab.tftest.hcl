# GitLab VM and cloud-init; plan only, creates nothing.

run "gitlab_vm" {
  command = plan

  assert {
    condition     = azurerm_linux_virtual_machine.gitlab[0].disable_password_authentication
    error_message = "Password login must be off."
  }

  assert {
    condition     = azurerm_linux_virtual_machine.gitlab[0].disk_controller_type == "NVMe"
    error_message = "Dsv6 sizes are NVMe-only; the VM must use the NVMe disk controller."
  }

  assert {
    condition     = strcontains(base64decode(azurerm_linux_virtual_machine.gitlab[0].custom_data), "/dev/nvme0n2")
    error_message = "The disk script must also find LUN 0 under NVMe."
  }

  assert {
    condition     = strcontains(base64decode(azurerm_linux_virtual_machine.gitlab[0].custom_data), "gpg --batch --yes --dearmor")
    error_message = "gpg must overwrite the keyring without a prompt, so the script can be re-run."
  }

  assert {
    condition     = strcontains(base64decode(azurerm_linux_virtual_machine.gitlab[0].custom_data), "apt-get -o DPkg::Lock::Timeout=600 install -y gitlab-ee=")
    error_message = "apt must wait for the dpkg lock held by first-boot jobs."
  }

  assert {
    condition     = strcontains(base64decode(azurerm_linux_virtual_machine.gitlab[0].custom_data), "install -y gitlab-ee=${var.gitlab_version}")
    error_message = "gitlab-ee must be installed at the pinned version."
  }

  assert {
    condition     = strcontains(base64decode(azurerm_linux_virtual_machine.gitlab[0].custom_data), "external_url 'https://${var.dns_label}.${var.location}.cloudapp.azure.com'")
    error_message = "external_url must be the HTTPS FQDN."
  }

  assert {
    condition     = strcontains(base64decode(azurerm_linux_virtual_machine.gitlab[0].custom_data), "letsencrypt['enable'] = true")
    error_message = "Let's Encrypt must be on."
  }

  assert {
    condition     = strcontains(base64decode(azurerm_linux_virtual_machine.gitlab[0].custom_data), "MOUNT=/var/opt/gitlab")
    error_message = "The data disk script must mount /var/opt/gitlab."
  }

  # The disk script must run before the package install.
  assert {
    condition     = can(regex("(?ms)^\\s*/usr/local/sbin/prepare-gitlab-disk\\.sh\\s*$.*install -y gitlab-ee=", base64decode(azurerm_linux_virtual_machine.gitlab[0].custom_data)))
    error_message = "The data disk script must run before the GitLab install."
  }

  assert {
    condition     = azurerm_virtual_machine_data_disk_attachment.gitlab_data[0].lun == 0
    error_message = "Data disk must be at LUN 0."
  }

  assert {
    condition     = azurerm_managed_disk.gitlab_data[0].public_network_access_enabled == false && azurerm_managed_disk.gitlab_data[0].network_access_policy == "DenyAll"
    error_message = "The data disk must not allow export or import over the public network."
  }

  assert {
    condition     = strcontains(base64decode(azurerm_linux_virtual_machine.gitlab[0].custom_data), "signup_enabled: false")
    error_message = "Sign-up must be disabled after install."
  }
}

run "existing_gitlab_creates_only_runners" {
  command = plan

  variables {
    create_gitlab = false
    admin_cidrs   = []
    dns_label     = ""
  }

  assert {
    condition     = length(azurerm_linux_virtual_machine.gitlab) == 0 && length(azurerm_public_ip.gitlab) == 0 && length(azurerm_network_security_rule.gitlab) == 0 && length(azurerm_subnet.gitlab) == 0
    error_message = "Without create_gitlab there must be no GitLab VM, public IP, subnet or NSG rule."
  }

  assert {
    condition     = toset(keys(azurerm_linux_virtual_machine.runner)) == toset(["plan", "apply"])
    error_message = "The runners are created in both modes."
  }

  assert {
    condition     = toset(keys(azurerm_dev_test_global_vm_shutdown_schedule.vm)) == toset(["runner-plan", "runner-apply"])
    error_message = "Without a GitLab VM only the runners get a shutdown schedule."
  }
}
