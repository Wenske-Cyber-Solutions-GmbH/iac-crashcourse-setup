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

# TODO 1 (main.tf, new file): module "naming" with source "Azure/naming/azurerm", version "~> 0.4", suffix a list of "lab1" and the participant number.
# TODO 2 (main.tf): a locals block with tags, a map with the keys managed_by, course and participant (from the variable of that name).
# TODO 3 (main.tf): data "azurerm_resource_group" "lab" with name from var.resource_group_name; it only reads the group.
# TODO 4 (main.tf): azurerm_network_security_group "lab1" and azurerm_route_table "lab1" with name from the naming module (network_security_group.name, route_table.name), location and resource_group_name from step 3, tags from step 2.
# TODO 5 (outputs.tf, new file): outputs "nsg_id" and "route_table_id", each with value set to the id of the matching resource from step 4.
