variable "environment" {
  type        = string
  description = "nonprod or prod. Becomes part of the names."

  validation {
    condition     = contains(["nonprod", "prod"], var.environment)
    error_message = "environment must be nonprod or prod."
  }
}

variable "address_space" {
  type        = list(string)
  description = "Address range of the network, for example [\"10.30.0.0/24\"]. The subnets are cut from the first entry."

  validation {
    condition     = length(var.address_space) > 0 && alltrue([for cidr in var.address_space : can(cidrhost(cidr, 0))])
    error_message = "address_space needs at least one range such as 10.31.0.0/24."
  }
}

variable "participant" {
  type        = string
  description = "Two-digit participant number, for example 07."

  validation {
    condition     = can(regex("^[0-9]{2}$", var.participant))
    error_message = "participant must be exactly two digits, for example 07."
  }
}

variable "resource_group_name" {
  type        = string
  description = "Existing resource group for the network. The module does not create it."

  validation {
    condition     = length(var.resource_group_name) > 0
    error_message = "resource_group_name must not be empty."
  }
}
