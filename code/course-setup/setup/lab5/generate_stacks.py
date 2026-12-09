#!/usr/bin/env python3
"""Generate one OpenTofu folder per course participant plus the GitLab CI file.

Usage:
    generate_stacks.py --groups <json> --tag v1.0.0 --repo <path>
                       [--capstone-source <path>] [--overwrite]
"""
import argparse
import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import course_env  # noqa: E402

COMPONENT = "$CI_SERVER_FQDN/{group}/opentofu-pipeline/validate-plan-apply"
# OpenTofu version the course uses; one of the versions the component pins.
TF_VERSION = "1.13.10"
STAGES = ("validate", "plan", "review", "apply", "cleanup")
NUMBER_RE = re.compile(r"^[0-9]{2}$")
# Only v1 of the component; another major would change the inputs.
TAG_RE = re.compile(r"^v1\.\d+\.\d+$")
GROUP_RE = re.compile(r"^rg-course-([0-9]{2})$")

VERSIONS = """\
terraform {
  required_version = ">= 1.9.0, < 2.0.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.81"
    }
  }

  # GitLab-managed state; the pipeline sets the TF_HTTP_* variables.
  backend "http" {}
}
"""

PROVIDERS = """\
provider "azurerm" {
  features {}

  subscription_id = var.subscription_id

  # The runners only have rights on the resource groups, not the subscription.
  resource_provider_registrations = "none"
}
"""

VARIABLES = """\
variable "subscription_id" {
  type        = string
  description = "Azure subscription ID (GUID) this code deploys into."

  validation {
    condition     = can(regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", var.subscription_id))
    error_message = "subscription_id must be a GUID, for example 00000000-0000-0000-0000-000000000000."
  }
}

variable "address_space" {
  type        = list(string)
  default     = ["10.40.@OCTET@.0/24"]
  description = "Address space of the virtual network, as CIDR blocks. Unique per participant."

  validation {
    condition     = length(var.address_space) > 0 && alltrue([for cidr in var.address_space : can(cidrhost(cidr, 0))])
    error_message = "address_space must contain at least one entry and every entry must be a valid CIDR block, for example 10.40.1.0/24."
  }
}

variable "subnet_prefixes" {
  type        = list(string)
  default     = ["10.40.@OCTET@.0/26"]
  description = "Address prefixes of the subnet, as CIDR blocks. Must lie inside address_space."

  validation {
    condition     = length(var.subnet_prefixes) > 0 && alltrue([for cidr in var.subnet_prefixes : can(cidrhost(cidr, 0))])
    error_message = "subnet_prefixes must contain at least one entry and every entry must be a valid CIDR block, for example 10.40.1.0/26."
  }
}
"""

MAIN = """\
module "naming" {
  #checkov:skip=CKV_TF_1:Registry modules are pinned by version constraint; the registry source has no commit hash to pin
  source  = "Azure/naming/azurerm"
  version = "~> 0.4"
  suffix  = ["course", "@NN@"]
}

# Fixed in code so this can never deploy into another participant's group.
locals {
  resource_group_name = "@GROUP@"

  tags = {
    managed_by  = "opentofu"
    course      = "iac-crash-course"
    participant = "@NN@"
  }
}

# This code creates no resource group: location comes from the existing one.
data "azurerm_resource_group" "main" {
  name = local.resource_group_name
}

resource "azurerm_virtual_network" "main" {
  name                = module.naming.virtual_network.name
  location            = data.azurerm_resource_group.main.location
  resource_group_name = data.azurerm_resource_group.main.name
  address_space       = var.address_space

  tags = local.tags
}

resource "azurerm_subnet" "main" {
  name                 = module.naming.subnet.name
  resource_group_name  = data.azurerm_resource_group.main.name
  virtual_network_name = azurerm_virtual_network.main.name
  address_prefixes     = var.subnet_prefixes
}

# No custom rules: the defaults already deny inbound traffic from the internet.
resource "azurerm_network_security_group" "main" {
  name                = module.naming.network_security_group.name
  location            = data.azurerm_resource_group.main.location
  resource_group_name = data.azurerm_resource_group.main.name

  tags = local.tags
}

resource "azurerm_subnet_network_security_group_association" "main" {
  subnet_id                 = azurerm_subnet.main.id
  network_security_group_id = azurerm_network_security_group.main.id
}
"""

OUTPUTS = """\
output "vnet_id" {
  description = "ID of the virtual network."
  value       = azurerm_virtual_network.main.id
}

output "subnet_id" {
  description = "ID of the subnet."
  value       = azurerm_subnet.main.id
}

output "nsg_id" {
  description = "ID of the network security group."
  value       = azurerm_network_security_group.main.id
}
"""


def fail(message):
    print(f"error: {message}", file=sys.stderr)
    sys.exit(1)


def load_groups(path):
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, json.JSONDecodeError) as exc:
        fail(f"cannot read groups file {path}: {exc}")
    # `tofu output -json` wraps every output as {"value": ..., "type": ...}.
    if isinstance(data, dict) and "participant_resource_groups" in data:
        data = data["participant_resource_groups"]
    if isinstance(data, dict) and isinstance(data.get("value"), dict):
        data = data["value"]
    if not isinstance(data, dict) or not data:
        fail("groups input must be a non-empty map of participant number to group name")
    for nn, group in data.items():
        if not NUMBER_RE.match(nn):
            fail(f"participant number {nn!r} is not two digits")
        if not isinstance(group, str):
            fail(f"group of participant {nn} is not a string")
        match = GROUP_RE.match(group)
        if not match or match.group(1) != nn:
            fail(f"group {group!r} of participant {nn} does not match rg-course-{nn}")
    return data


def render_stack(nn, group):
    octet = str(int(nn))
    main = MAIN.replace("@NN@", nn).replace("@GROUP@", group)
    return {
        "versions.tf": VERSIONS,
        "providers.tf": PROVIDERS,
        "variables.tf": VARIABLES.replace("@OCTET@", octet),
        "main.tf": main,
        "outputs.tf": OUTPUTS,
    }


CAPSTONE_PARTICIPANT = """\
# Do not change this file, or the code could end up in another participant's group.
locals {
  resource_group_name = "@GROUP@"
  participant         = "@NN@"
}
"""

CAPSTONE_IGNORED = {".terraform", ".terraform.lock.hcl", "tests"}


def check_capstone_source(path):
    source = Path(path)
    if not source.is_dir():
        fail(f"capstone source {source} is not a directory")
    for required in ("participant.tf", "main.tf"):
        if not (source / required).is_file():
            fail(f"capstone source {source} has no {required}")
    return source


def render_capstone(source, target, nn, group):
    """Copy the capstone start state to target; return False if target exists."""
    if target.exists():
        return False
    shutil.copytree(source, target, ignore=shutil.ignore_patterns(*CAPSTONE_IGNORED))
    (target / "participant.tf").write_text(
        CAPSTONE_PARTICIPANT.replace("@NN@", nn).replace("@GROUP@", group)
    )
    return True


def folder(nn):
    """Top-level folder of one participant; also its tf_root, job suffix and state name."""
    return f"terraform-{nn}"


def capstone_folder(nn):
    return f"terraform-{nn}-capstone"


def render_ci(numbers, tag, template_group, capstone=False):
    lines = ["---", "workflow:", "  rules:", "    - when: always", "", "stages:"]
    lines += [f"  - {stage}" for stage in STAGES]
    lines += ["", "include:"]
    for nn in numbers:
        folders = [folder(nn), capstone_folder(nn)] if capstone else [folder(nn)]
        for name in folders:
            lines += [
                f"  - component: {COMPONENT.format(group=template_group)}@{tag}",
                "    inputs:",
                f"      tf_root: '{name}'",
                "      tf_implementation: tofu",
                f'      tf_version: "{TF_VERSION}"',
                "      use_terragrunt: false",
            ]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--groups", required=True, help="tofu output -json file of course-setup")
    parser.add_argument("--tag", required=True, help="component tag, for example v1.0.0")
    parser.add_argument("--repo", required=True, help="path of the azure-infra-course checkout")
    parser.add_argument("--capstone-source", help="path of course-labs/extra/06-capstone/start; renders terraform-<nn>-capstone/ (default: off)")
    parser.add_argument("--overwrite", action="store_true",
                        help="rewrite existing terraform-<nn>/ folders (default: keep them, so participant work survives a rerun)")
    args = parser.parse_args()

    if not TAG_RE.match(args.tag):
        fail(f"tag {args.tag!r} must look like v1.0.0 (pinned v1 release, never a branch)")
    try:
        template_group = course_env.group("TEMPLATE_GROUP")
    except course_env.SettingError as exc:
        fail(str(exc))
    groups = load_groups(args.groups)
    repo = Path(args.repo)
    if not repo.is_dir():
        fail(f"repo path {repo} is not a directory")

    capstone = check_capstone_source(args.capstone_source) if args.capstone_source else None
    numbers = sorted(groups)
    for nn in numbers:
        target = repo / folder(nn)
        # Keep participant work unless --overwrite is given.
        if target.exists() and not args.overwrite:
            print(f"kept existing {folder(nn)} (not overwritten; use --overwrite to rewrite)")
        else:
            target.mkdir(parents=True, exist_ok=True)
            for name, content in render_stack(nn, groups[nn]).items():
                (target / name).write_text(content)
        if capstone:
            if render_capstone(capstone, repo / capstone_folder(nn), nn, groups[nn]):
                print(f"wrote {capstone_folder(nn)}")
            else:
                print(f"kept existing {capstone_folder(nn)} (not overwritten)")
    (repo / ".gitlab-ci.yml").write_text(render_ci(numbers, args.tag, template_group, capstone=bool(capstone)))
    print(f"processed {len(numbers)} participants, wrote .gitlab-ci.yml (component tag {args.tag})")


if __name__ == "__main__":
    main()
