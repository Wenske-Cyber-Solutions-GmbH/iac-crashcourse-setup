variable "name_suffix" {
  type        = list(string)
  description = "Suffix parts for the Azure naming module, for example [\"spoke\", \"nonprod\", \"07\"]. Becomes part of all resource names."

  validation {
    condition     = length(var.name_suffix) > 0 && alltrue([for part in var.name_suffix : can(regex("^[a-z0-9]+$", part))])
    error_message = "name_suffix needs at least one entry; every entry consists of lowercase letters and digits."
  }
}

variable "resource_group_name" {
  type        = string
  description = "Existing resource group that receives the resources. The module does not create it."

  validation {
    condition     = length(var.resource_group_name) > 0
    error_message = "resource_group_name must not be empty."
  }
}

variable "location" {
  type        = string
  description = "Azure region of the resources, usually the location of the resource group."

  validation {
    condition     = length(var.location) > 0
    error_message = "location must not be empty."
  }
}

variable "address_space" {
  type        = list(string)
  description = "Address space of the virtual network as a list of CIDR blocks."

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

  validation {
    condition     = alltrue([for key in keys(var.subnets) : can(regex("^[a-z]{2,10}$", key))])
    error_message = "Subnet keys must consist of 2 to 10 lowercase letters, for example app or data."
  }

  validation {
    condition     = alltrue([for subnet in values(var.subnets) : can(cidrhost(subnet.address_prefix, 0))])
    error_message = "Every address_prefix must be a CIDR block, for example 10.30.0.0/26."
  }
}

variable "tags" {
  type        = map(string)
  description = "Tags for all taggable resources of the module."
  default     = {}
}
