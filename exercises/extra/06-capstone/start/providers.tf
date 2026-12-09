provider "azurerm" {
  features {}

  subscription_id = var.subscription_id

  # Participants may not register resource providers on the subscription.
  resource_provider_registrations = "none"
}
