terraform {
  required_version = ">= 1.9.0, < 2.0.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.81"
    }
  }
}

provider "azurerm" {
  features {}

  subscription_id = var.subscription_id

  # Participants may not register resource providers on the subscription.
  resource_provider_registrations = "none"
}

# One spoke network: a VNet, two subnets, two NSGs and the links between them.
module "spoke_nonprod" {
  source              = "./modules/spoke"
  environment         = "nonprod"
  address_space       = ["10.30.0.0/24"]
  participant         = var.participant
  resource_group_name = var.resource_group_name
}

# The copy for prod: a new block name and two changed values.
module "spoke_prod" {
  source              = "./modules/spoke"
  environment         = "prod"
  address_space       = ["10.31.0.0/24"]
  participant         = var.participant
  resource_group_name = var.resource_group_name
}
