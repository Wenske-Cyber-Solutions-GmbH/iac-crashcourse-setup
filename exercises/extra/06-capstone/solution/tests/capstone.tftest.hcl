mock_provider "azurerm" {
  mock_data "azurerm_resource_group" {
    defaults = {
      location = "swedencentral"
    }
  }

  # Well-formed IDs, a different one per instance, so a crossed reference shows up below.
  override_resource {
    target = azurerm_virtual_network.hub
    values = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Network/virtualNetworks/vnet-hub"
    }
  }

  override_resource {
    target = module.spoke["nonprod"].azurerm_virtual_network.this
    values = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Network/virtualNetworks/vnet-nonprod"
    }
  }

  override_resource {
    target = module.spoke["prod"].azurerm_virtual_network.this
    values = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Network/virtualNetworks/vnet-prod"
    }
  }

  mock_resource "azurerm_virtual_network" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Network/virtualNetworks/vnet-mock"
    }
  }

  mock_resource "azurerm_subnet" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Network/virtualNetworks/vnet-mock/subnets/snet-mock"
    }
  }

  mock_resource "azurerm_network_security_group" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Network/networkSecurityGroups/nsg-mock"
    }
  }

  mock_resource "azurerm_private_dns_zone" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-test/providers/Microsoft.Network/privateDnsZones/course.internal"
    }
  }
}

variables {
  subscription_id     = "00000000-0000-0000-0000-000000000000"
  resource_group_name = "rg-test"
  participant         = "00"
}

run "hub_and_spokes" {
  command = apply

  assert {
    condition     = toset(keys(module.spoke)) == toset(["nonprod", "prod"])
    error_message = "There must be exactly the spokes nonprod and prod."
  }

  assert {
    condition = (
      azurerm_virtual_network.hub.name == "vnet-cap-hub-00"
      && module.spoke["nonprod"].vnet_name == "vnet-cap-spoke-nonprod-00"
      && module.spoke["prod"].vnet_name == "vnet-cap-spoke-prod-00"
    )
    error_message = "VNet names must come from the naming module: vnet-cap-hub-00, vnet-cap-spoke-nonprod-00, vnet-cap-spoke-prod-00."
  }

  # The three address spaces must not overlap, or peering is refused.
  assert {
    condition = (
      azurerm_virtual_network.hub.address_space == toset(["10.50.0.0/24"])
      && var.spokes["nonprod"].address_space == tolist(["10.51.0.0/24"])
      && var.spokes["prod"].address_space == tolist(["10.52.0.0/24"])
    )
    error_message = "Defaults must be 10.50.0.0/24 (hub), 10.51.0.0/24 (nonprod) and 10.52.0.0/24 (prod)."
  }

  assert {
    condition     = azurerm_virtual_network.hub.tags == tomap({ managed_by = "opentofu", course = "iac-crash-course", participant = "00" })
    error_message = "The hub VNet must carry the three course tags."
  }

  assert {
    condition     = output.hub_vnet_id == azurerm_virtual_network.hub.id && toset(keys(output.spokes)) == toset(["nonprod", "prod"])
    error_message = "The outputs must expose the hub ID and the spokes by environment."
  }
}

run "peering_both_directions" {
  command = apply

  assert {
    condition = (
      toset(keys(azurerm_virtual_network_peering.hub_to_spoke)) == toset(["nonprod", "prod"])
      && toset(keys(azurerm_virtual_network_peering.spoke_to_hub)) == toset(["nonprod", "prod"])
    )
    error_message = "Every spoke needs one peering from the hub and one back to the hub."
  }

  # hub -> spoke: lives in the hub VNet, points at the spoke.
  assert {
    condition = (
      azurerm_virtual_network_peering.hub_to_spoke["nonprod"].virtual_network_name == "vnet-cap-hub-00"
      && azurerm_virtual_network_peering.hub_to_spoke["nonprod"].remote_virtual_network_id == module.spoke["nonprod"].vnet_id
      && endswith(azurerm_virtual_network_peering.hub_to_spoke["nonprod"].remote_virtual_network_id, "/virtualNetworks/vnet-nonprod")
      && azurerm_virtual_network_peering.hub_to_spoke["prod"].virtual_network_name == "vnet-cap-hub-00"
      && azurerm_virtual_network_peering.hub_to_spoke["prod"].remote_virtual_network_id == module.spoke["prod"].vnet_id
      && endswith(azurerm_virtual_network_peering.hub_to_spoke["prod"].remote_virtual_network_id, "/virtualNetworks/vnet-prod")
    )
    error_message = "hub_to_spoke must start in the hub VNet and point at the VNet of the same spoke."
  }

  # spoke -> hub: lives in the spoke VNet, points at the hub.
  assert {
    condition = (
      azurerm_virtual_network_peering.spoke_to_hub["nonprod"].virtual_network_name == "vnet-cap-spoke-nonprod-00"
      && azurerm_virtual_network_peering.spoke_to_hub["prod"].virtual_network_name == "vnet-cap-spoke-prod-00"
      && azurerm_virtual_network_peering.spoke_to_hub["nonprod"].remote_virtual_network_id == azurerm_virtual_network.hub.id
      && azurerm_virtual_network_peering.spoke_to_hub["prod"].remote_virtual_network_id == azurerm_virtual_network.hub.id
      && endswith(azurerm_virtual_network_peering.spoke_to_hub["prod"].remote_virtual_network_id, "/virtualNetworks/vnet-hub")
    )
    error_message = "spoke_to_hub must start in the VNet of its own spoke and point at the hub."
  }

  assert {
    condition = (
      azurerm_virtual_network_peering.hub_to_spoke["nonprod"].name == "vpeer-cap-hub-to-nonprod-00"
      && azurerm_virtual_network_peering.hub_to_spoke["prod"].name == "vpeer-cap-hub-to-prod-00"
      && azurerm_virtual_network_peering.spoke_to_hub["nonprod"].name == "vpeer-cap-nonprod-to-hub-00"
      && azurerm_virtual_network_peering.spoke_to_hub["prod"].name == "vpeer-cap-prod-to-hub-00"
    )
    error_message = "Peering names must come from the naming module (vpeer-cap-<from>-to-<to>-00)."
  }

  assert {
    condition = alltrue([
      for peering in concat(values(azurerm_virtual_network_peering.hub_to_spoke), values(azurerm_virtual_network_peering.spoke_to_hub)) :
      peering.allow_virtual_network_access
    ])
    error_message = "All peerings must allow access between the virtual networks."
  }

  # Forwarded traffic stays off: there is no firewall or gateway in the hub.
  assert {
    condition = alltrue([
      for peering in concat(values(azurerm_virtual_network_peering.hub_to_spoke), values(azurerm_virtual_network_peering.spoke_to_hub)) :
      peering.allow_forwarded_traffic == false
    ])
    error_message = "No peering may allow forwarded traffic."
  }
}

run "private_dns_linked_to_all" {
  command = apply

  assert {
    condition     = azurerm_private_dns_zone.lab.name == "course.internal"
    error_message = "The private DNS zone must be course.internal by default."
  }

  assert {
    condition     = azurerm_private_dns_zone.lab.tags == tomap({ managed_by = "opentofu", course = "iac-crash-course", participant = "00" })
    error_message = "The DNS zone must carry the three course tags."
  }

  assert {
    condition     = toset(keys(azurerm_private_dns_zone_virtual_network_link.lab)) == toset(["hub", "nonprod", "prod"])
    error_message = "The zone must be linked to the hub and to both spokes."
  }

  # Each link must point at its own VNet, not just at some VNet.
  assert {
    condition = (
      azurerm_private_dns_zone_virtual_network_link.lab["hub"].virtual_network_id == azurerm_virtual_network.hub.id
      && endswith(azurerm_private_dns_zone_virtual_network_link.lab["hub"].virtual_network_id, "/virtualNetworks/vnet-hub")
      && azurerm_private_dns_zone_virtual_network_link.lab["nonprod"].virtual_network_id == module.spoke["nonprod"].vnet_id
      && endswith(azurerm_private_dns_zone_virtual_network_link.lab["nonprod"].virtual_network_id, "/virtualNetworks/vnet-nonprod")
      && azurerm_private_dns_zone_virtual_network_link.lab["prod"].virtual_network_id == module.spoke["prod"].vnet_id
      && endswith(azurerm_private_dns_zone_virtual_network_link.lab["prod"].virtual_network_id, "/virtualNetworks/vnet-prod")
    )
    error_message = "Every DNS link must reference the VNet it is named after."
  }

  assert {
    condition = (
      azurerm_private_dns_zone_virtual_network_link.lab["hub"].name == "link-vnet-cap-hub-00"
      && azurerm_private_dns_zone_virtual_network_link.lab["nonprod"].name == "link-vnet-cap-spoke-nonprod-00"
      && azurerm_private_dns_zone_virtual_network_link.lab["prod"].name == "link-vnet-cap-spoke-prod-00"
    )
    error_message = "Links must be named link-<VNet name>."
  }

  assert {
    condition = alltrue([
      for link in values(azurerm_private_dns_zone_virtual_network_link.lab) :
      link.private_dns_zone_name == "course.internal" && !link.registration_enabled
      && link.tags == tomap({ managed_by = "opentofu", course = "iac-crash-course", participant = "00" })
    ])
    error_message = "Links belong to the zone, do not register hosts automatically and carry the course tags."
  }
}

run "invalid_hub_address_space_rejected" {
  command = plan

  variables {
    hub_address_space = ["not-a-cidr"]
  }

  expect_failures = [var.hub_address_space]
}
