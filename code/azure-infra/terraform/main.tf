module "naming" {
  #checkov:skip=CKV_TF_1:Registry modules are pinned by version constraint; the registry source has no commit hash to pin
  source  = "Azure/naming/azurerm"
  version = "~> 0.4"
  suffix  = ["example"]
}

# The resource group exists already; its location is used.
data "azurerm_resource_group" "main" {
  name = var.resource_group_name
}

resource "azurerm_virtual_network" "main" {
  name                = module.naming.virtual_network.name
  location            = data.azurerm_resource_group.main.location
  resource_group_name = data.azurerm_resource_group.main.name
  address_space       = var.address_space

  tags = {
    managed_by = "opentofu"
  }
}

resource "azurerm_subnet" "main" {
  name                 = module.naming.subnet.name
  resource_group_name  = data.azurerm_resource_group.main.name
  virtual_network_name = azurerm_virtual_network.main.name
  address_prefixes     = var.subnet_prefixes
}

# The default rules already deny inbound traffic from the internet.
resource "azurerm_network_security_group" "main" {
  name                = module.naming.network_security_group.name
  location            = data.azurerm_resource_group.main.location
  resource_group_name = data.azurerm_resource_group.main.name

  tags = {
    managed_by = "opentofu"
  }
}

resource "azurerm_subnet_network_security_group_association" "main" {
  subnet_id                 = azurerm_subnet.main.id
  network_security_group_id = azurerm_network_security_group.main.id
}
