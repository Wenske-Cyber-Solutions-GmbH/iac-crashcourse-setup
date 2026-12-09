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

variable "environment" {
  type        = string
  description = "Environment of the spoke network: nonprod or prod. Becomes part of the resource names."
  default     = "nonprod"

  validation {
    condition     = contains(["nonprod", "prod"], var.environment)
    error_message = "environment must be nonprod or prod."
  }
}

variable "address_space" {
  type        = list(string)
  description = "Address space of the virtual network as a list of CIDR blocks."
  default     = ["10.30.0.0/24"]

  validation {
    condition     = length(var.address_space) > 0 && alltrue([for cidr in var.address_space : can(cidrhost(cidr, 0))])
    error_message = "address_space must contain at least one entry, and every entry must be a CIDR block, for example 10.30.0.0/24."
  }
}

variable "subnets" {
  type = map(object({
    address_prefix = string
  }))
  description = "Subnets of the virtual network. The map key becomes part of the subnet and NSG names (2 to 10 lowercase letters); each subnet gets its own network security group."
  default = {
    app  = { address_prefix = "10.30.0.0/26" }
    data = { address_prefix = "10.30.0.64/26" }
  }

  validation {
    condition     = alltrue([for key in keys(var.subnets) : can(regex("^[a-z]{2,10}$", key))])
    error_message = "Subnet keys must consist of 2 to 10 lowercase letters, for example app or data."
  }

  validation {
    condition     = alltrue([for subnet in values(var.subnets) : can(cidrhost(subnet.address_prefix, 0))])
    error_message = "Every address_prefix must be a CIDR block, for example 10.30.0.0/26."
  }
}
