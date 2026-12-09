# Lab 3 -> Lab 4: the nonprod resources move into module.spoke["nonprod"], nothing is rebuilt.

# Keeps the random_string resources of the naming module, so the plan destroys nothing.
moved {
  from = module.naming
  to   = module.spoke["nonprod"].module.naming
}

moved {
  from = azurerm_virtual_network.this
  to   = module.spoke["nonprod"].azurerm_virtual_network.this
}

moved {
  from = azurerm_subnet.this
  to   = module.spoke["nonprod"].azurerm_subnet.this
}

moved {
  from = azurerm_network_security_group.this
  to   = module.spoke["nonprod"].azurerm_network_security_group.this
}

moved {
  from = azurerm_subnet_network_security_group_association.this
  to   = module.spoke["nonprod"].azurerm_subnet_network_security_group_association.this
}

# For a Lab 2 state that skipped Lab 3: the chain spoke -> this -> module still works.
moved {
  from = azurerm_virtual_network.spoke
  to   = azurerm_virtual_network.this
}
