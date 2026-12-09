variable "subscription_id" {
  type        = string
  description = "Azure subscription ID (GUID) of the sandbox subscription."

  validation {
    condition     = can(regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", var.subscription_id))
    error_message = "subscription_id must be a GUID, for example 00000000-0000-0000-0000-000000000000."
  }
}

variable "resource_group_name" {
  type        = string
  description = "Existing resource group of the participant. The lab does not create it; its location is used for all resources."

  validation {
    condition     = length(var.resource_group_name) > 0
    error_message = "resource_group_name must not be empty."
  }
}

variable "participant" {
  type        = string
  description = "Two-digit participant number, for example 07. 00 is the trainer's test participant."

  validation {
    condition     = can(regex("^[0-9]{2}$", var.participant))
    error_message = "participant must be exactly two digits, for example 07."
  }
}

variable "spokes" {
  type = map(object({
    address_space = list(string)
    subnets = map(object({
      address_prefix = string
    }))
  }))
  description = "Spoke networks by environment. The map key (nonprod or prod) becomes part of the resource names; each spoke gets one VNet with its subnets and one NSG per subnet."
  default = {
    nonprod = {
      address_space = ["10.30.0.0/24"]
      subnets = {
        app  = { address_prefix = "10.30.0.0/26" }
        data = { address_prefix = "10.30.0.64/26" }
      }
    }
    prod = {
      address_space = ["10.31.0.0/24"]
      subnets = {
        app  = { address_prefix = "10.31.0.0/26" }
        data = { address_prefix = "10.31.0.64/26" }
      }
    }
  }

  validation {
    condition     = alltrue([for key in keys(var.spokes) : contains(["nonprod", "prod"], key)])
    error_message = "Spoke keys must be nonprod or prod."
  }
}
