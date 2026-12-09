terraform {
  required_version = ">= 1.9.0, < 2.0.0"

  # Empty on purpose: address and credentials come from the TF_HTTP_* variables.
  backend "http" {}

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.81"
    }
  }
}
