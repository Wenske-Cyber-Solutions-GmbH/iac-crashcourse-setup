# Inputs and resource groups; plan only, creates nothing.

run "valid_inputs_create_two_resource_groups" {
  command = plan

  assert {
    condition     = azurerm_resource_group.main.location == "swedencentral" && azurerm_resource_group.lab.location == "swedencentral"
    error_message = "Both resource groups must default to swedencentral (Dsv6 quota is only available there)."
  }

  assert {
    condition     = azurerm_resource_group.main.name != azurerm_resource_group.lab.name
    error_message = "Main and lab resource groups need distinct names."
  }

  assert {
    condition     = azurerm_resource_group.lab.tags["managed_by"] == "terraform" && azurerm_resource_group.main.tags["purpose"] == "iac-course-test"
    error_message = "Required tags are missing."
  }
}

run "rejects_open_admin_cidr" {
  command = plan

  variables {
    admin_cidrs = ["0.0.0.0/0"]
  }

  expect_failures = [var.admin_cidrs]
}

run "rejects_empty_admin_cidrs" {
  command = plan

  variables {
    admin_cidrs = []
  }

  expect_failures = [var.admin_cidrs]
}

run "rejects_malformed_cidr" {
  command = plan

  variables {
    admin_cidrs = ["300.1.1.1/32"]
  }

  expect_failures = [var.admin_cidrs]
}

run "rejects_internet_wide_cidr_in_disguise" {
  command = plan

  variables {
    admin_cidrs = ["203.0.113.10/0"]
  }

  expect_failures = [var.admin_cidrs]
}

run "rejects_broad_cidr" {
  command = plan

  variables {
    admin_cidrs = ["10.0.0.0/8"]
  }

  expect_failures = [var.admin_cidrs]
}

run "accepts_slash_24" {
  command = plan

  variables {
    admin_cidrs = ["203.0.113.0/24"]
  }

  # SSH gets exactly the admin ranges; HTTPS may carry more.
  assert {
    condition     = contains(azurerm_network_security_rule.gitlab["https-admin"].source_address_prefixes, "203.0.113.0/24")
    error_message = "A /24 office range must be accepted on 443."
  }

  assert {
    condition     = azurerm_network_security_rule.gitlab["ssh-admin"].source_address_prefixes == toset(["203.0.113.0/24"])
    error_message = "A /24 office range must be accepted on 22."
  }
}

run "rejects_bad_dns_label" {
  command = plan

  variables {
    dns_label = "Bad_Label"
  }

  expect_failures = [var.dns_label]
}

run "rejects_non_ssh_key" {
  command = plan

  variables {
    ssh_public_key = "-----BEGIN PRIVATE KEY-----"
  }

  expect_failures = [var.ssh_public_key]
}
