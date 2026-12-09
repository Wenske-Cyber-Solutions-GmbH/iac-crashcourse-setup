# All names come from the official naming module, one instance per part.

module "naming" {
  #checkov:skip=CKV_TF_1:Naming module from the registry with a version constraint
  source  = "Azure/naming/azurerm"
  version = "~> 0.4"
  suffix  = [var.project, var.environment]
}

module "naming_lab" {
  #checkov:skip=CKV_TF_1:Naming module from the registry with a version constraint
  source  = "Azure/naming/azurerm"
  version = "~> 0.4"
  suffix  = [var.project, var.environment, "lab"]
}

module "naming_srv" {
  #checkov:skip=CKV_TF_1:Naming module from the registry with a version constraint
  source  = "Azure/naming/azurerm"
  version = "~> 0.4"
  suffix  = [var.project, var.environment, "srv"]
}

module "naming_runners" {
  #checkov:skip=CKV_TF_1:Naming module from the registry with a version constraint
  source  = "Azure/naming/azurerm"
  version = "~> 0.4"
  suffix  = [var.project, var.environment, "runners"]
}

module "naming_runner" {
  #checkov:skip=CKV_TF_1:Naming module from the registry with a version constraint
  for_each = local.runners

  source  = "Azure/naming/azurerm"
  version = "~> 0.4"
  suffix  = [var.project, var.environment, each.key]
}
