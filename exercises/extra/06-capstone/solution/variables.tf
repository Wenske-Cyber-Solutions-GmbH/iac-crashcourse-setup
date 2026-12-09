variable "subscription_id" {
  type        = string
  description = "Azure subscription ID (GUID) of the sandbox subscription."

  validation {
    condition     = can(regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", var.subscription_id))
    error_message = "subscription_id must be a GUID, for example 00000000-0000-0000-0000-000000000000."
  }
}

variable "spokes" {
  type = map(object({
    address_space = list(string)
    subnets = map(object({
      address_prefix = string
    }))
  }))
  description = "Spoke networks by environment. The map key (nonprod or prod) becomes part of the resource names; each spoke gets one VNet with its subnets and one NSG per subnet."
  default = {
    nonprod = {
      address_space = ["10.51.0.0/24"]
      subnets = {
        app  = { address_prefix = "10.51.0.0/26" }
        data = { address_prefix = "10.51.0.64/26" }
      }
    }
    prod = {
      address_space = ["10.52.0.0/24"]
      subnets = {
        app  = { address_prefix = "10.52.0.0/26" }
        data = { address_prefix = "10.52.0.64/26" }
      }
    }
  }

  validation {
    condition     = alltrue([for key in keys(var.spokes) : contains(["nonprod", "prod"], key)])
    error_message = "Spoke keys must be nonprod or prod."
  }
}

variable "hub_address_space" {
  type        = list(string)
  description = "Address space of the hub virtual network as a list of CIDR blocks. Must not overlap with the spokes."
  default     = ["10.50.0.0/24"]

  validation {
    condition     = length(var.hub_address_space) > 0 && alltrue([for cidr in var.hub_address_space : can(cidrhost(cidr, 0))])
    error_message = "hub_address_space must contain at least one entry, and every entry must be a CIDR block, for example 10.50.0.0/24."
  }
}

variable "dns_zone_name" {
  type        = string
  description = "Name of the private DNS zone that is linked to the hub and both spokes. A lab-internal zone; it is not resolvable from outside."
  default     = "course.internal"

  validation {
    condition     = can(regex("^([a-z0-9]([a-z0-9-]*[a-z0-9])?\\.)+[a-z]{2,}$", var.dns_zone_name))
    error_message = "dns_zone_name must be a DNS name in lowercase letters, digits and hyphens, for example course.internal."
  }
}
