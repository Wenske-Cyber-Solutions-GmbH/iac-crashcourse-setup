resource "azurerm_virtual_network" "main" {
  name                = module.naming.virtual_network.name
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  address_space       = ["10.42.0.0/24"]
  tags                = local.tags
}

# GitLab VM has its own public IP, which also gives it outbound access.
resource "azurerm_subnet" "gitlab" {
  count = var.create_gitlab ? 1 : 0

  name                            = module.naming_srv.subnet.name
  resource_group_name             = azurerm_resource_group.main.name
  virtual_network_name            = azurerm_virtual_network.main.name
  address_prefixes                = ["10.42.0.0/26"]
  default_outbound_access_enabled = false
}

# Runners have no public IP; outbound goes through the NAT gateway.
resource "azurerm_subnet" "runners" {
  name                            = module.naming_runners.subnet.name
  resource_group_name             = azurerm_resource_group.main.name
  virtual_network_name            = azurerm_virtual_network.main.name
  address_prefixes                = ["10.42.0.64/26"]
  default_outbound_access_enabled = false
}

# GitLab NSG

locals {
  # The rule for the runners' NAT address is a separate resource below.
  gitlab_nsg_rules = {
    "https-admin" = {
      priority        = 100
      access          = "Allow"
      protocol        = "Tcp"
      port            = "443"
      source_prefix   = null
      source_prefixes = distinct(concat(var.admin_cidrs, var.https_only_cidrs))
    }
    "ssh-admin" = {
      priority        = 110
      access          = "Allow"
      protocol        = "Tcp"
      port            = "22"
      source_prefix   = null
      source_prefixes = var.admin_cidrs
    }
    # Port 80 only serves the Let's Encrypt challenge and the HTTPS redirect.
    "http-acme" = {
      priority        = 130
      access          = "Allow"
      protocol        = "Tcp"
      port            = "80"
      source_prefix   = "Internet"
      source_prefixes = null
    }
    "deny-all-inbound" = {
      priority        = 4096
      access          = "Deny"
      protocol        = "*"
      port            = "*"
      source_prefix   = "*"
      source_prefixes = null
    }
  }
}

resource "azurerm_network_security_group" "gitlab" {
  count = var.create_gitlab ? 1 : 0

  name                = module.naming_srv.network_security_group.name
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  tags                = local.tags
}

resource "azurerm_network_security_rule" "gitlab" {
  #checkov:skip=CKV_AZURE_160:Port 80 from the internet is required for the Let's Encrypt HTTP-01 challenge and the HTTPS redirect (design decision)
  for_each = { for k, v in local.gitlab_nsg_rules : k => v if var.create_gitlab }

  name                        = each.key
  priority                    = each.value.priority
  direction                   = "Inbound"
  access                      = each.value.access
  protocol                    = each.value.protocol
  source_port_range           = "*"
  destination_port_range      = each.value.port
  source_address_prefix       = each.value.source_prefix
  source_address_prefixes     = each.value.source_prefixes
  destination_address_prefix  = "*"
  resource_group_name         = azurerm_resource_group.main.name
  network_security_group_name = azurerm_network_security_group.gitlab[0].name
}

# Runners reach GitLab by its public name, so traffic arrives from the NAT IP.
resource "azurerm_network_security_rule" "gitlab_from_runners" {
  count = var.create_gitlab ? 1 : 0

  name                        = "https-runners"
  priority                    = 120
  direction                   = "Inbound"
  access                      = "Allow"
  protocol                    = "Tcp"
  source_port_range           = "*"
  destination_port_range      = "443"
  source_address_prefix       = "${azurerm_public_ip.nat.ip_address}/32"
  destination_address_prefix  = "*"
  resource_group_name         = azurerm_resource_group.main.name
  network_security_group_name = azurerm_network_security_group.gitlab[0].name
}

resource "azurerm_subnet_network_security_group_association" "gitlab" {
  count = var.create_gitlab ? 1 : 0

  subnet_id                 = azurerm_subnet.gitlab[0].id
  network_security_group_id = azurerm_network_security_group.gitlab[0].id
}

# Runner NSG

resource "azurerm_network_security_group" "runners" {
  name                = module.naming_runners.network_security_group.name
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  tags                = local.tags
}

resource "azurerm_network_security_rule" "runners" {
  for_each = {
    "deny-all-inbound" = { priority = 4096 }
  }

  name                        = each.key
  priority                    = each.value.priority
  direction                   = "Inbound"
  access                      = "Deny"
  protocol                    = "*"
  source_port_range           = "*"
  destination_port_range      = "*"
  source_address_prefix       = "*"
  destination_address_prefix  = "*"
  resource_group_name         = azurerm_resource_group.main.name
  network_security_group_name = azurerm_network_security_group.runners.name
}

resource "azurerm_subnet_network_security_group_association" "runners" {
  subnet_id                 = azurerm_subnet.runners.id
  network_security_group_id = azurerm_network_security_group.runners.id
}

# NAT gateway for runner egress

resource "azurerm_public_ip" "nat" {
  name                = module.naming_runners.public_ip.name
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  allocation_method   = "Static"
  sku                 = "Standard"
  tags                = local.tags
}

resource "azurerm_nat_gateway" "runners" {
  name                = module.naming_runners.nat_gateway.name
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  sku_name            = "Standard"
  tags                = local.tags
}

resource "azurerm_nat_gateway_public_ip_association" "runners" {
  nat_gateway_id       = azurerm_nat_gateway.runners.id
  public_ip_address_id = azurerm_public_ip.nat.id
}

resource "azurerm_subnet_nat_gateway_association" "runners" {
  subnet_id      = azurerm_subnet.runners.id
  nat_gateway_id = azurerm_nat_gateway.runners.id
}
