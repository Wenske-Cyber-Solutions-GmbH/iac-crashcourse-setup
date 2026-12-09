variable "subscription_id" {
  description = "ID of the sandbox subscription."
  type        = string

  validation {
    condition     = can(regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", var.subscription_id))
    error_message = "subscription_id must be a GUID."
  }
}

variable "location" {
  description = "Azure region of the participant resource groups."
  type        = string
  default     = "swedencentral"
}

variable "participants" {
  description = "Two-digit participant numbers; 00 is the trainer's test participant."
  type        = list(string)

  validation {
    condition     = alltrue([for p in var.participants : can(regex("^[0-9]{2}$", p))])
    error_message = "Each participant must be a two-digit string such as \"01\"."
  }

  validation {
    condition     = length(var.participants) == length(distinct(var.participants))
    error_message = "Participant numbers must be unique."
  }

  validation {
    condition     = length(var.participants) <= 20
    error_message = "At most 20 participants."
  }
}

variable "participant_object_ids" {
  description = "Entra object ID per participant number. Participants without an entry get no role (for example 00)."
  type        = map(string)
  default     = {}

  validation {
    condition     = alltrue([for id in values(var.participant_object_ids) : can(regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", id))])
    error_message = "Object IDs must be GUIDs."
  }

  validation {
    condition     = alltrue([for k in keys(var.participant_object_ids) : contains(var.participants, k)])
    error_message = "Every key in participant_object_ids must be one of the participants."
  }

  validation {
    condition     = length(distinct([for v in values(var.participant_object_ids) : lower(v)])) == length(var.participant_object_ids)
    error_message = "Object IDs must be distinct: one ID on two participants would give one person access to another's group."
  }
}

variable "plan_sp_display_name" {
  description = "Display name of the plan runner service principal (Reader). Set in setup/course.env."
  type        = string
}

variable "apply_sp_display_name" {
  description = "Display name of the apply runner service principal (Owner). Set in setup/course.env."
  type        = string
}

variable "budget_per_group" {
  description = "Monthly budget per participant group, in the subscription currency."
  type        = number

  validation {
    condition     = var.budget_per_group > 0
    error_message = "budget_per_group must be greater than 0."
  }
}

variable "budget_contact_emails" {
  description = "Recipients of the budget alerts."
  type        = list(string)

  validation {
    condition     = length(var.budget_contact_emails) >= 1
    error_message = "At least one contact email is required."
  }
}

variable "allow_destroy_with_contents" {
  description = "Set to true only at teardown, after list_leftovers.py: allows destroying groups that still contain resources."
  type        = bool
  default     = false
}
