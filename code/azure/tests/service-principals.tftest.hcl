# Runner service principals; fully mocked with fake public certificates.

mock_provider "azurerm" {
  mock_resource "azurerm_resource_group" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-mock"
    }
  }

  mock_resource "azurerm_subnet" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-mock/providers/Microsoft.Network/virtualNetworks/vnet-mock/subnets/snet-mock"
    }
  }

  mock_resource "azurerm_public_ip" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-mock/providers/Microsoft.Network/publicIPAddresses/pip-mock"
    }
  }

  mock_resource "azurerm_network_security_group" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-mock/providers/Microsoft.Network/networkSecurityGroups/nsg-mock"
    }
  }

  mock_resource "azurerm_nat_gateway" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-mock/providers/Microsoft.Network/natGateways/ng-mock"
    }
  }

  mock_resource "azurerm_network_interface" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-mock/providers/Microsoft.Network/networkInterfaces/nic-mock"
    }
  }

  mock_resource "azurerm_virtual_network" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-mock/providers/Microsoft.Network/virtualNetworks/vnet-mock"
    }
  }

  mock_resource "azurerm_managed_disk" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-mock/providers/Microsoft.Compute/disks/disk-mock"
    }
  }

  mock_resource "azurerm_linux_virtual_machine" {
    defaults = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-mock/providers/Microsoft.Compute/virtualMachines/vm-mock"
    }
  }

  mock_resource "azurerm_user_assigned_identity" {
    defaults = {
      id           = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-mock/providers/Microsoft.ManagedIdentity/userAssignedIdentities/id-mock"
      principal_id = "00000000-0000-0000-0000-000000000007"
      client_id    = "00000000-0000-0000-0000-000000000008"
    }
  }
}

mock_provider "azuread" {
  mock_resource "azuread_application" {
    defaults = {
      id        = "/applications/00000000-0000-0000-0000-000000000001"
      client_id = "00000000-0000-0000-0000-000000000002"
      object_id = "00000000-0000-0000-0000-000000000001"
    }
  }

  mock_resource "azuread_service_principal" {
    defaults = {
      id        = "00000000-0000-0000-0000-000000000003"
      object_id = "00000000-0000-0000-0000-000000000003"
      client_id = "00000000-0000-0000-0000-000000000002"
    }
  }

  mock_data "azuread_client_config" {
    defaults = {
      object_id = "00000000-0000-0000-0000-000000000004"
      tenant_id = "00000000-0000-0000-0000-000000000005"
      client_id = "00000000-0000-0000-0000-000000000006"
    }
  }
}

run "two_certificates" {
  command = apply

  # Give the lab group its own id so a wrong scope would show.
  override_resource {
    target = azurerm_resource_group.lab
    values = {
      id = "/subscriptions/00000000-0000-0000-0000-000000000000/resourceGroups/rg-mock-lab"
    }
  }

  variables {
    runner_sp_certificates = {
      plan  = "-----BEGIN CERTIFICATE-----\nZmFrZQ==\n-----END CERTIFICATE-----"
      apply = "-----BEGIN CERTIFICATE-----\nZmFrZTI=\n-----END CERTIFICATE-----"
    }
  }

  assert {
    condition     = length(azuread_application.runner) == 2 && length(azuread_service_principal.runner) == 2 && length(azuread_application_certificate.runner) == 2
    error_message = "Two certificates must give two applications, two service principals and two certificates."
  }

  assert {
    condition     = azuread_application.runner["plan"].display_name == "sp-${var.project}-${var.environment}-plan"
    error_message = "Display name must be sp-<project>-<environment>-<key>."
  }

  assert {
    condition     = alltrue([for c in azuread_application_certificate.runner : c.type == "AsymmetricX509Cert"])
    error_message = "Certificates must be of type AsymmetricX509Cert."
  }

  assert {
    condition     = azurerm_role_assignment.runner_sp["plan"].role_definition_name == "Reader" && azurerm_role_assignment.runner_sp["apply"].role_definition_name == "Owner"
    error_message = "plan must be Reader, apply must be Owner."
  }

  assert {
    condition     = azurerm_resource_group.lab.id != azurerm_resource_group.main.id
    error_message = "Test setup: lab and main resource group must have different ids."
  }

  assert {
    condition     = alltrue([for r in azurerm_role_assignment.runner_sp : r.scope == azurerm_resource_group.lab.id && r.principal_type == "ServicePrincipal"])
    error_message = "Roles only on the lab resource group, for service principals."
  }

  assert {
    condition     = toset(keys(output.runner_sp_client_ids)) == toset(["plan", "apply"])
    error_message = "runner_sp_client_ids must list plan and apply."
  }
}

run "no_certificates" {
  command = apply

  variables {
    runner_sp_certificates = {}
  }

  assert {
    condition     = length(azuread_application.runner) == 0 && length(azuread_service_principal.runner) == 0 && length(azuread_application_certificate.runner) == 0 && length(azurerm_role_assignment.runner_sp) == 0
    error_message = "An empty map must create none of these resources."
  }
}

run "private_key_rejected" {
  command = plan

  variables {
    runner_sp_certificates = {
      plan = "-----BEGIN CERTIFICATE-----\nZmFrZQ==\n-----END CERTIFICATE-----\n-----BEGIN PRIVATE KEY-----\nZmFrZQ==\n-----END PRIVATE KEY-----"
    }
  }

  expect_failures = [var.runner_sp_certificates]
}

run "non_certificate_rejected" {
  command = plan

  variables {
    runner_sp_certificates = {
      plan = "not a certificate"
    }
  }

  expect_failures = [var.runner_sp_certificates]
}

run "unknown_key_rejected" {
  command = plan

  variables {
    runner_sp_certificates = {
      admin = "-----BEGIN CERTIFICATE-----\nZmFrZQ==\n-----END CERTIFICATE-----"
    }
  }

  expect_failures = [var.runner_sp_certificates]
}
