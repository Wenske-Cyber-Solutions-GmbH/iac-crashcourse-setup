module "naming" {
  #checkov:skip=CKV_TF_1:Registry modules are pinned by version constraint; the registry source has no commit hash to pin
  source  = "Azure/naming/azurerm"
  version = "~> 0.4"
  suffix  = ["lab1", var.participant]
}

locals {
  tags = {
    managed_by  = "opentofu"
    course      = "iac-crash-course"
    participant = var.participant
  }
}

# The lab creates no resource group: the participant's group already exists.
data "azurerm_resource_group" "lab" {
  name = var.resource_group_name
}

# No custom rules: the default rules already block inbound internet traffic.
resource "azurerm_network_security_group" "lab1" {
  name                = module.naming.network_security_group.name
  location            = data.azurerm_resource_group.lab.location
  resource_group_name = data.azurerm_resource_group.lab.name

  tags = local.tags
}

resource "azurerm_route_table" "lab1" {
  name                = module.naming.route_table.name
  location            = data.azurerm_resource_group.lab.location
  resource_group_name = data.azurerm_resource_group.lab.name

  tags = local.tags
}
