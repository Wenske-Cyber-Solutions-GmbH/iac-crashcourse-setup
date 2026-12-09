terraform {
  # Kept OpenTofu-compatible: no Terraform-only language features.
  required_version = ">= 1.9.0, < 2.0.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.81"
    }
    # Needed for the runner app registrations (MPL-2.0, same publisher).
    azuread = {
      source  = "hashicorp/azuread"
      version = "~> 3.10"
    }
  }
}

provider "azurerm" {
  features {}

  subscription_id = var.subscription_id

  # Resource providers are registered once by hand (see README).
  resource_provider_registrations = "none"
}
