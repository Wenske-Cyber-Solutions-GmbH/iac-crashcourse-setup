provider "azurerm" {
  features {}

  subscription_id = var.subscription_id

  # The runners only have rights on the resource groups, not the subscription.
  resource_provider_registrations = "none"
}
