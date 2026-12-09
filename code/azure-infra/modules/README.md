# Modules

Child modules shared by several root modules live here, one directory per module
(for example `modules/network/`). A module holds resources and their variables
and outputs, but no provider configuration and no backend.

A root module such as `terraform/` references a module by relative path:

```hcl
module "network" {
  source = "../modules/network"
}
```

Changes below `modules/` trigger the jobs of every root module.
