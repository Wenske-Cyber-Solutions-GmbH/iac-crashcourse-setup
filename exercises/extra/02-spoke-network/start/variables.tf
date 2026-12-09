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

# TODO 1 (main.tf): module "naming" ("Azure/naming/azurerm", version ~> 0.4, suffix ["spoke", var.environment, var.participant]), local.tags (managed_by, course, participant) and the resource group data source, as in extra/01.
# TODO 2 (main.tf): azurerm_virtual_network.spoke with var.address_space.
# TODO 3 (main.tf): azurerm_subnet.this with for_each = var.subnets, named after the naming module subnet name, a hyphen and each.key.
# TODO 4 (main.tf): azurerm_network_security_group.this with for_each = var.subnets, same name pattern.
# TODO 5 (main.tf): azurerm_subnet_network_security_group_association.this with for_each = var.subnets, linking subnet and NSG of the same [each.key].
# TODO 6 (outputs.tf): outputs vnet_id, subnet_ids and nsg_ids.
