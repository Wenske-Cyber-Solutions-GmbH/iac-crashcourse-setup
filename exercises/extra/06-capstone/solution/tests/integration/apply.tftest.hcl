# Creates real resources in Azure and destroys them again; run only on purpose with -test-directory=tests/integration.

run "apply_capstone" {
  command = apply

  assert {
    condition     = azurerm_virtual_network.hub.name == "vnet-cap-hub-${var.participant}"
    error_message = "The hub VNet name must come from the naming module."
  }

  assert {
    condition = alltrue([
      for key in ["nonprod", "prod"] : (
        azurerm_virtual_network_peering.hub_to_spoke[key].remote_virtual_network_id == module.spoke[key].vnet_id
        && azurerm_virtual_network_peering.spoke_to_hub[key].remote_virtual_network_id == azurerm_virtual_network.hub.id
      )
    ])
    error_message = "Both spokes must be peered with the hub in both directions."
  }

  assert {
    condition = (
      azurerm_private_dns_zone_virtual_network_link.lab["hub"].virtual_network_id == azurerm_virtual_network.hub.id
      && azurerm_private_dns_zone_virtual_network_link.lab["nonprod"].virtual_network_id == module.spoke["nonprod"].vnet_id
      && azurerm_private_dns_zone_virtual_network_link.lab["prod"].virtual_network_id == module.spoke["prod"].vnet_id
    )
    error_message = "The private DNS zone must be linked to the hub and both spokes."
  }

  assert {
    condition     = azurerm_virtual_network.hub.tags["participant"] == var.participant && azurerm_virtual_network.hub.tags["managed_by"] == "opentofu"
    error_message = "The hub VNet must carry the course tags."
  }
}
