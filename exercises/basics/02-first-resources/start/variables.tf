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
