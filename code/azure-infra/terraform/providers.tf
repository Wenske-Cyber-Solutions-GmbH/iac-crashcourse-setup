provider "azurerm" {
  features {}

  subscription_id = var.subscription_id

  # The runners have no rights on the subscription; sign-in comes from the runner configuration.
  resource_provider_registrations = "none"
}
