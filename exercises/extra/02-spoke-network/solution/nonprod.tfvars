# Values for nonprod only; your IDs stay in lab2.local.tfvars.
environment   = "nonprod"
address_space = ["10.30.0.0/24"]

subnets = {
  app  = { address_prefix = "10.30.0.0/26" }
  data = { address_prefix = "10.30.0.64/26" }
}
