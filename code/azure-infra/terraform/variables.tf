variable "subscription_id" {
  type        = string
  description = "Azure subscription ID (GUID) the stack deploys into."

  validation {
    condition     = can(regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", var.subscription_id))
    error_message = "subscription_id must be a GUID, for example 00000000-0000-0000-0000-000000000000."
  }
}

variable "resource_group_name" {
  type        = string
  description = "Existing resource group for the stack. The stack does not create it; its location is used for all resources."
}

variable "address_space" {
  type        = list(string)
  default     = ["10.20.0.0/24"]
  description = "Address space of the virtual network, as CIDR blocks."

  validation {
    condition     = length(var.address_space) > 0 && alltrue([for cidr in var.address_space : can(cidrhost(cidr, 0))])
    error_message = "address_space must contain at least one entry and every entry must be a valid CIDR block, for example 10.20.0.0/24."
  }
}

variable "subnet_prefixes" {
  type        = list(string)
  default     = ["10.20.0.0/26"]
  description = "Address prefixes of the subnet, as CIDR blocks. Must lie inside address_space."

  validation {
    condition     = length(var.subnet_prefixes) > 0 && alltrue([for cidr in var.subnet_prefixes : can(cidrhost(cidr, 0))])
    error_message = "subnet_prefixes must contain at least one entry and every entry must be a valid CIDR block, for example 10.20.0.0/26."
  }
}
