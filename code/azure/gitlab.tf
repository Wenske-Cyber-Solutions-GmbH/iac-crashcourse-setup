locals {
  gitlab_fqdn = "${var.dns_label}.${var.location}.cloudapp.azure.com"
}

resource "azurerm_public_ip" "gitlab" {
  count = var.create_gitlab ? 1 : 0

  name                = module.naming_srv.public_ip.name
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  allocation_method   = "Static"
  sku                 = "Standard"
  domain_name_label   = var.dns_label
  tags                = local.tags
}

resource "azurerm_network_interface" "gitlab" {
  count = var.create_gitlab ? 1 : 0

  name                = module.naming_srv.network_interface.name
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  tags                = local.tags

  ip_configuration {
    name                          = "ipconfig1"
    subnet_id                     = azurerm_subnet.gitlab[0].id
    private_ip_address_allocation = "Dynamic"
    public_ip_address_id          = azurerm_public_ip.gitlab[0].id
  }
}

resource "azurerm_linux_virtual_machine" "gitlab" {
  #checkov:skip=CKV_AZURE_50:Run Command (a VM extension) is the documented admin path, e.g. reading the initial root password
  count = var.create_gitlab ? 1 : 0

  name                            = module.naming_srv.linux_virtual_machine.name
  location                        = azurerm_resource_group.main.location
  resource_group_name             = azurerm_resource_group.main.name
  size                            = var.gitlab_vm_size
  admin_username                  = "azureuser"
  disable_password_authentication = true
  disk_controller_type            = "NVMe"
  network_interface_ids           = [azurerm_network_interface.gitlab[0].id]
  tags                            = local.tags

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

  custom_data = base64encode(templatefile("${path.module}/cloud-init/gitlab.yaml.tftpl", {
    fqdn           = local.gitlab_fqdn
    gitlab_version = var.gitlab_version
  }))

  # Managed storage account for the serial console.
  boot_diagnostics {}

  # Let's Encrypt needs port 80 open before the VM boots.
  depends_on = [
    azurerm_subnet_network_security_group_association.gitlab,
    azurerm_network_security_rule.gitlab,
    azurerm_network_security_rule.gitlab_from_runners,
  ]

  lifecycle {
    # Replacing the VM would lose GitLab's secrets; upgrade in place instead.
    ignore_changes = [custom_data, admin_ssh_key]
  }
}

resource "azurerm_managed_disk" "gitlab_data" {
  count = var.create_gitlab ? 1 : 0

  #checkov:skip=CKV_AZURE_93:Throwaway sandbox; platform-managed keys are enough, a customer-managed key would need Key Vault and a disk encryption set
  name                          = module.naming_srv.managed_disk.name
  location                      = azurerm_resource_group.main.location
  resource_group_name           = azurerm_resource_group.main.name
  storage_account_type          = "Premium_LRS"
  create_option                 = "Empty"
  disk_size_gb                  = var.gitlab_data_disk_gb
  public_network_access_enabled = false
  network_access_policy         = "DenyAll"
  tags                          = local.tags
}

resource "azurerm_virtual_machine_data_disk_attachment" "gitlab_data" {
  count = var.create_gitlab ? 1 : 0

  managed_disk_id    = azurerm_managed_disk.gitlab_data[0].id
  virtual_machine_id = azurerm_linux_virtual_machine.gitlab[0].id
  lun                = 0
  caching            = "ReadWrite"
}
