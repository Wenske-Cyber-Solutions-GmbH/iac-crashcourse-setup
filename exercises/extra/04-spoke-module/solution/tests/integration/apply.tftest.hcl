# Creates real resources in Azure and destroys them again; run only on purpose with -test-directory=tests/integration.

run "apply" {
  command = apply

  assert {
    condition     = sort(keys(output.spokes)) == tolist(["nonprod", "prod"])
    error_message = "The default spokes are nonprod and prod."
  }

  assert {
    condition = alltrue([
      for env, spoke in output.spokes :
      can(regex("(?i)/resourceGroups/${var.resource_group_name}/providers/Microsoft.Network/virtualNetworks/vnet-spoke-${env}-${var.participant}$", spoke.vnet_id))
    ])
    error_message = "Every vnet_id must be vnet-spoke-<env>-<participant> in the participant's resource group."
  }

  assert {
    condition = alltrue([
      for env, spoke in output.spokes :
      sort(keys(spoke.subnet_ids)) == tolist(["app", "data"]) && sort(keys(spoke.nsg_ids)) == tolist(["app", "data"])
    ])
    error_message = "Every spoke must have the subnets and NSGs app and data."
  }

  assert {
    condition = alltrue([
      for env, spoke in output.spokes :
      alltrue([
        for key, id in spoke.nsg_ids :
        can(regex("(?i)/networkSecurityGroups/nsg-spoke-${env}-${var.participant}-${key}$", id))
      ])
    ])
    error_message = "NSG names must follow the naming module."
  }

  assert {
    condition = (
      module.spoke["nonprod"].vnet_id != module.spoke["prod"].vnet_id
      && module.spoke["nonprod"].vnet_id != ""
    )
    error_message = "The two spokes must be separate VNets."
  }
}
