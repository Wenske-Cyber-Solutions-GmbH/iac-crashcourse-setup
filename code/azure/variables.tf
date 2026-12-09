variable "subscription_id" {
  description = "Subscription the stack deploys into."
  type        = string
}

variable "create_gitlab" {
  description = "Create a GitLab server. false: use an existing GitLab; only the runners, their identities and network are created."
  type        = bool
  default     = true
}

variable "location" {
  description = "Azure region for all resources. The subscription needs Dsv6 quota there."
  type        = string
  default     = "swedencentral"
}

variable "project" {
  description = "Project part of all resource names."
  type        = string
  default     = "gitlab"
}

variable "environment" {
  description = "Environment part of all resource names."
  type        = string
  default     = "course"
}

variable "admin_cidrs" {
  description = "Source ranges allowed to reach GitLab on 443 and 22. Never the whole internet. Only used with create_gitlab."
  type        = list(string)
  default     = []

  validation {
    condition     = !var.create_gitlab || length(var.admin_cidrs) > 0
    error_message = "admin_cidrs must contain at least one range when create_gitlab is true."
  }

  validation {
    condition     = alltrue([for c in var.admin_cidrs : can(cidrhost(c, 0))])
    error_message = "Every admin_cidrs entry must be a valid CIDR range, for example 203.0.113.10/32."
  }

  # Only IPv4 ranges of /24 or narrower, so nothing broad slips in.
  validation {
    condition     = alltrue([for c in var.admin_cidrs : can(regex("^\\d{1,3}(\\.\\d{1,3}){3}/(2[4-9]|3[0-2])$", c))])
    error_message = "Every admin_cidrs entry must be an IPv4 range of /24 or narrower, for example 203.0.113.10/32."
  }
}

variable "https_only_cidrs" {
  description = "Extra source ranges allowed on 443 only, never on 22. A shared egress address (e.g. Global Secure Access) opens GitLab to every tenant behind it: add only on purpose and remove after use."
  type        = list(string)
  default     = []

  validation {
    condition     = alltrue([for c in var.https_only_cidrs : can(regex("^\\d{1,3}(\\.\\d{1,3}){3}/(2[4-9]|3[0-2])$", c)) && can(cidrhost(c, 0))])
    error_message = "Every https_only_cidrs entry must be an IPv4 range of /24 or narrower, for example 203.0.113.10/32."
  }
}

variable "ssh_public_key" {
  description = "SSH public key for the admin user on all VMs. Public key only."
  type        = string

  validation {
    condition     = startswith(var.ssh_public_key, "ssh-ed25519 ") || startswith(var.ssh_public_key, "ssh-rsa ")
    error_message = "ssh_public_key must be an OpenSSH public key (ssh-ed25519 or ssh-rsa)."
  }
}

variable "dns_label" {
  description = "DNS label of the GitLab public IP; becomes <label>.<region>.cloudapp.azure.com. Must be free in the region. Only used with create_gitlab."
  type        = string
  default     = ""

  validation {
    condition     = (!var.create_gitlab && var.dns_label == "") || can(regex("^[a-z][a-z0-9-]{1,61}[a-z0-9]$", var.dns_label))
    error_message = "dns_label: 3-63 characters, lowercase letters, digits and hyphens, starting with a letter (required when create_gitlab is true)."
  }
}

variable "gitlab_version" {
  description = "Pinned gitlab-ee package version."
  type        = string
  default     = "19.6.1-ee.0"
}

variable "runner_version" {
  description = "Pinned gitlab-runner package version."
  type        = string
  default     = "19.6.0-1"
}

variable "gitlab_vm_size" {
  description = "VM size of the GitLab server. Dsv6 is NVMe-only."
  type        = string
  default     = "Standard_D4s_v6"
}

variable "runner_vm_size" {
  description = "VM size of each runner. Dsv6 is NVMe-only."
  type        = string
  default     = "Standard_D2s_v6"
}

variable "gitlab_data_disk_gb" {
  description = "Size of the GitLab data disk in GiB."
  type        = number
  default     = 128
}

variable "shutdown_time" {
  description = "Daily auto-shutdown time, HHMM."
  type        = string
  default     = "2000"
}

variable "shutdown_timezone" {
  description = "Time zone of the auto-shutdown."
  type        = string
  default     = "W. Europe Standard Time"
}

variable "budget_amount" {
  description = "Monthly budget per resource group (alerts at 80 % and 100 %). Required: the sandbox has no spending limit."
  type        = number

  validation {
    condition     = var.budget_amount > 0
    error_message = "budget_amount must be greater than 0."
  }
}

variable "budget_contact_emails" {
  description = "Recipients of budget alerts. Required."
  type        = list(string)

  validation {
    condition     = length(var.budget_contact_emails) > 0 && alltrue([for e in var.budget_contact_emails : strcontains(e, "@")])
    error_message = "budget_contact_emails needs at least one e-mail address."
  }
}

variable "runner_sp_certificates" {
  description = "Public PEM certificates for the runner service principals, by role (plan, apply). Public certificates only; private keys stay on the runner VM."
  type        = map(string)
  default     = {}

  validation {
    condition     = alltrue([for k in keys(var.runner_sp_certificates) : contains(["plan", "apply"], k)])
    error_message = "runner_sp_certificates may only have the keys plan and apply."
  }

  validation {
    condition     = alltrue([for v in values(var.runner_sp_certificates) : !strcontains(v, "PRIVATE KEY")])
    error_message = "runner_sp_certificates must hold public certificates only; a private key was found."
  }

  validation {
    condition     = alltrue([for v in values(var.runner_sp_certificates) : strcontains(v, "BEGIN CERTIFICATE")])
    error_message = "Every runner_sp_certificates value must be a PEM certificate (BEGIN CERTIFICATE)."
  }
}
