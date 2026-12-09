output "spokes" {
  description = "IDs of the spoke networks by environment: vnet_id, subnet_ids and nsg_ids."
  value = {
    for key, spoke in module.spoke : key => {
      vnet_id    = spoke.vnet_id
      subnet_ids = spoke.subnet_ids
      nsg_ids    = spoke.nsg_ids
    }
  }
}
