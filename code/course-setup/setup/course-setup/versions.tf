terraform {
  # Kept OpenTofu-compatible: no Terraform-only language features.
  required_version = ">= 1.9.0, < 2.0.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.81"
    }
    # Only used to look up the two runner service principals by display name.
    azuread = {
      source  = "hashicorp/azuread"
      version = "~> 3.10"
    }
  }
}
