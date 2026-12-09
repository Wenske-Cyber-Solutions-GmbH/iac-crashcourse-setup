variable "subscription_id" {
  type        = string
  description = "ID of the course subscription, from the invitation."

  validation {
    condition     = can(regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", var.subscription_id))
    error_message = "subscription_id must be the subscription ID from the invitation, for example 00000000-0000-0000-0000-000000000000."
  }
}

variable "resource_group_name" {
  type        = string
  description = "Your resource group, from the invitation, for example rg-course-07."

  validation {
    condition     = length(var.resource_group_name) > 0
    error_message = "resource_group_name must not be empty."
  }
}

variable "participant" {
  type        = string
  description = "Your two-digit participant number, for example 07."

  validation {
    condition     = can(regex("^[0-9]{2}$", var.participant))
    error_message = "participant must be exactly two digits, for example 07."
  }
}

variable "subnets" {
  type = map(object({
    address_prefix = string
  }))
  description = "Subnets of the network. The key becomes part of the names, the address range must lie in 10.30.0.0/24."

  validation {
    condition     = alltrue([for key in keys(var.subnets) : can(regex("^[a-z]{2,10}$", key))])
    error_message = "Subnet keys must be 2 to 10 lowercase letters, for example app or mgmt."
  }

  validation {
    condition     = alltrue([for subnet in values(var.subnets) : can(cidrhost(subnet.address_prefix, 0))])
    error_message = "Every address_prefix must be a range such as 10.30.0.128/26."
  }
}
