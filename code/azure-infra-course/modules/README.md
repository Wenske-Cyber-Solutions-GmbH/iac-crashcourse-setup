# Modules

Shared modules, one folder per module (for example `modules/network/`). In the
course this folder is empty.

A folder such as `terraform-01/` references a module by relative path:

```hcl
module "network" {
  source = "../modules/network"
}
```

A change below `modules/` starts the jobs of all folders on `main`.
