# The participant-specific inputs live only in this file.
variable "resource_group_name" {
  type        = string
  description = "Existing resource group of the participant. This code does not create it; its location is used for all resources."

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

locals {
  resource_group_name = var.resource_group_name
  participant         = var.participant
}
