# Your values from the invitation, for example rg-course-07 and 07.
subscription_id     = ""
resource_group_name = ""
participant         = ""

subnets = {
  app  = { address_prefix = "10.30.0.0/26" }
  data = { address_prefix = "10.30.0.64/26" }
  mgmt = { address_prefix = "10.30.0.128/26" }
}
