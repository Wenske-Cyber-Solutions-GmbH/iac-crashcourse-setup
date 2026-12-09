# Network rules; plan only. The NAT rule is checked in the integration test.

run "network_rules" {
  command = plan

  assert {
    condition = alltrue([for r in azurerm_network_security_rule.gitlab :
      !(r.access == "Allow" && contains(["443", "22"], r.destination_port_range) &&
    contains(["*", "Internet", "0.0.0.0/0"], coalesce(r.source_address_prefix, "none")))])
    error_message = "443 and 22 must never be open to the internet."
  }

  assert {
    condition     = azurerm_network_security_rule.gitlab["https-admin"].source_address_prefixes == toset(concat(var.admin_cidrs, var.https_only_cidrs))
    error_message = "https-admin must allow exactly admin_cidrs plus https_only_cidrs."
  }

  assert {
    condition     = azurerm_network_security_rule.gitlab["ssh-admin"].source_address_prefixes == toset(var.admin_cidrs)
    error_message = "ssh-admin must allow exactly admin_cidrs."
  }

  assert {
    condition = (
      azurerm_network_security_rule.gitlab["http-acme"].access == "Allow" &&
      azurerm_network_security_rule.gitlab["http-acme"].direction == "Inbound" &&
      azurerm_network_security_rule.gitlab["http-acme"].destination_port_range == "80" &&
      azurerm_network_security_rule.gitlab["http-acme"].source_address_prefix == "Internet"
    )
    error_message = "Port 80 from Internet is required for Let's Encrypt."
  }

  assert {
    condition     = length([for r in azurerm_network_security_rule.runners : r if r.direction == "Inbound" && r.access == "Allow"]) == 0
    error_message = "Runner subnet must allow no inbound traffic."
  }

  assert {
    condition     = azurerm_subnet.runners.default_outbound_access_enabled == false && azurerm_subnet.gitlab[0].default_outbound_access_enabled == false
    error_message = "Subnets must not use default outbound access."
  }
}

# An extra HTTPS-only source (e.g. a shared egress address) must never reach SSH.
run "https_only_cidrs_open_only_https" {
  command = plan

  variables {
    https_only_cidrs = ["198.51.100.7/32"]
  }

  assert {
    condition     = contains(azurerm_network_security_rule.gitlab["https-admin"].source_address_prefixes, "198.51.100.7/32")
    error_message = "https_only_cidrs must be allowed on 443."
  }

  assert {
    condition     = azurerm_network_security_rule.gitlab["ssh-admin"].source_address_prefixes == toset(var.admin_cidrs)
    error_message = "https_only_cidrs must never be allowed on 22."
  }
}

run "rejects_broad_https_only_cidr" {
  command = plan

  variables {
    https_only_cidrs = ["0.0.0.0/0"]
  }

  expect_failures = [var.https_only_cidrs]
}
