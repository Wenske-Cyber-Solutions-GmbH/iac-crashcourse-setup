provider "azurerm" {
  features {
    resource_group {
      # Don't delete groups that still hold resources unless explicitly allowed.
      prevent_deletion_if_contains_resources = local.prevent_deletion_if_contains_resources
    }
  }

  subscription_id = var.subscription_id

  # Resource providers are registered once by hand (see README).
  resource_provider_registrations = "none"
}

# Uses the signed-in Azure CLI account; only reads the runner service principals.
provider "azuread" {}
