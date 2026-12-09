# Plan and apply run on separate VMs, each with exactly one identity.

resource "azurerm_user_assigned_identity" "runner" {
  for_each = local.runners

  name                = module.naming_runner[each.key].user_assigned_identity.name
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  tags                = local.tags
}

resource "azurerm_network_interface" "runner" {
  for_each = local.runners

  name                = module.naming_runner[each.key].network_interface.name
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  tags                = local.tags

  ip_configuration {
    name                          = "ipconfig1"
    subnet_id                     = azurerm_subnet.runners.id
    private_ip_address_allocation = "Dynamic"
  }
}

resource "azurerm_linux_virtual_machine" "runner" {
  #checkov:skip=CKV_AZURE_50:Run Command (a VM extension) is the only admin path; runners have no SSH exposure
  for_each = local.runners

  name                            = module.naming_runner[each.key].linux_virtual_machine.name
  location                        = azurerm_resource_group.main.location
  resource_group_name             = azurerm_resource_group.main.name
  size                            = var.runner_vm_size
  admin_username                  = "azureuser"
  disable_password_authentication = true
  disk_controller_type            = "NVMe"
  network_interface_ids           = [azurerm_network_interface.runner[each.key].id]
  tags                            = merge(local.tags, { runner = each.key })

  admin_ssh_key {
    username   = "azureuser"
    public_key = var.ssh_public_key
  }

  os_disk {
    caching              = "ReadWrite"
    storage_account_type = "Premium_LRS"
    disk_size_gb         = 64
  }

  source_image_reference {
    publisher = "Canonical"
    offer     = "ubuntu-24_04-lts"
    sku       = "server"
    version   = "latest"
  }

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.runner[each.key].id]
  }

  custom_data = base64encode(templatefile("${path.module}/cloud-init/runner.yaml.tftpl", {
    runner_version = var.runner_version
  }))

  boot_diagnostics {}

  # The runners need the NAT gateway for outbound traffic before they boot.
  depends_on = [
    azurerm_subnet_nat_gateway_association.runners,
    azurerm_nat_gateway_public_ip_association.runners,
    azurerm_subnet_network_security_group_association.runners,
  ]

  lifecycle {
    # Replacing the VM would lose its registration; upgrade in place instead.
    ignore_changes = [custom_data, admin_ssh_key]
  }
}

# Roles only on the lab resource group, never on the subscription.
resource "azurerm_role_assignment" "runner" {
  for_each = local.runners

  scope                = azurerm_resource_group.lab.id
  role_definition_name = each.value.role
  principal_id         = azurerm_user_assigned_identity.runner[each.key].principal_id
  principal_type       = "ServicePrincipal"
}
