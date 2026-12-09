# Capstone exercise: mini hub-and-spoke by merge request

## Goal

Optional extra. You build a small hub-and-spoke network in three merge
requests: hub VNet, peerings in both directions and a private DNS zone. You
need a GitLab account and you know the way from `basics/06-merge-request`.
Duration: about 60 minutes.

## What you do

1. The trainer creates the folder `terraform-<number>-capstone/` for you.
2. Create the branch `capstone-<number>-hub`, add the hub VNet and open
   merge request 1.
3. Wait until the trainer has merged and applied it.
4. In a new branch, add the peerings (merge request 2).
5. Wait for the trainer again.
6. In a new branch, add the private DNS zone (merge request 3).

## Expected result

The last line of the plan for each merge request:

```text
Merge Request 1:  3 to add, 0 to change, 0 to destroy.
Merge Request 2:  12 to add, 0 to change, 0 to destroy.
Merge Request 3:  4 to add, 0 to change, 0 to destroy.
```

## If something does not work

- The pipeline stops at `fmt_terraform-<number>-capstone`. Format the lines
  as in `basics/06-merge-request`.
- A plan shows `to destroy` greater than 0. Tell the trainer.
- The plan of merge request 2 shows the hub as new again. Merge request 1
  is not applied yet. Wait for it.

## Detailed instructions

### What you build

You build a small hub-and-spoke network, as it appears on a real platform,
and only through merge requests:

- one **hub VNet** in the middle,
- two **spoke VNets** (`nonprod` and `prod`), created with the module from
  Extra 4,
- **peerings** in both directions between the hub and each spoke,
- **one private DNS zone** that is linked to all three VNets.

This is a second folder next to your folder from `basics/06-merge-request`,
with its own state. There is deliberately no direct connection between the
spokes. Traffic from `nonprod` to `prod` would need a firewall or a gateway
in the hub; we do not build that here.

### Address plan

| Network  | Address space   |
| -------- | --------------- |
| Hub      | `10.50.0.0/24`  |
| nonprod  | `10.51.0.0/24`  |
| prod     | `10.52.0.0/24`  |

The ranges do not overlap: Azure rejects peering between networks with
overlapping address spaces. Everyone uses the same ranges. Do not change
them. That is not a problem, because each folder is in its own resource
group and is never connected to the network of anyone else.

### What you should know

**Peering needs two sides.** A peering is a separate resource for each
direction: the hub points to the spoke, and the spoke points to the hub. If
one side is missing, the peering stays at `Initiated` and no traffic flows.
So the code creates two peerings per spoke (`hub_to_spoke` and
`spoke_to_hub`). The key (`nonprod`, `prod`) is the same as in the module
call.

**Private DNS needs links.** A private DNS zone resolves names only in the
VNets it is linked to. There is one link per VNet (`hub`, `nonprod`,
`prod`). Automatic registration is off: the zone is an exercise object, and
nothing registers itself.

**Names.** All names come from the naming module `Azure/naming/azurerm`:
VNets, NSGs, subnets and the peerings (type `virtual_network_peering`, one
instance per direction and spoke). The part `cap` in the name prevents the
names from colliding with the spokes from Extra 4 in your resource group
(`vnet-cap-spoke-nonprod-<number>` instead of
`vnet-spoke-nonprod-<number>`). There are three documented exceptions, as
with the subnets and NSGs in Extra 2:

- The subnet and NSG names in the module append the key (`app`, `data`).
- The zone name `course.internal` is a DNS name, not an Azure resource
  name. So it is in a variable and does not come from the naming module.
- The links are called `link-` plus the name of the VNet. The naming module
  has no matching type for this.

### Preparation

- You have finished `basics/06-merge-request` and know the flow of branch,
  merge request, checks and plan.
- The trainer creates the folder for you: in the project
  `iac-course/azure-infra-course`, `terraform-<number>-capstone/` already
  exists. It contains the two spokes, the provider configuration and its own
  `modules/spoke/`, a copy of the module from Extra 4. The folder has its
  own state, separate from `terraform-<number>/`.
- Resource group and number are fixed in `participant.tf`. Do not change
  this file: otherwise your code could end up in someone else's group.
- The solution is in `solution/` for comparison.

### Steps

As in `basics/06-merge-request`, the trainer does the merge and the apply.
Create the next merge request only when the previous one is merged and
applied.

Change only files in `terraform-<number>-capstone/`. In every plan, read the
last line. If `to destroy` shows a number greater than 0, tell the trainer.

The plans count from the state the trainer applied before: the two spokes
(`18 to add`).

#### Merge request 1: hub VNet

Create a branch `capstone-<number>-hub`. In `variables.tf`, add the
variable `hub_address_space` (type `list(string)`, default
`["10.50.0.0/24"]`). In `main.tf`, add a second naming module
(`naming_hub`, suffix `["cap", "hub", local.participant]`) and an
`azurerm_virtual_network` for the hub with `local.tags`. The hub needs no
subnets.

Expected plan: `3 to add, 0 to change, 0 to destroy.` Only the VNet is
created in Azure; the two helper values of the naming module come on top.

#### Merge request 2: peerings in both directions

Create two peerings per spoke, `for_each = module.spoke`:

- `hub_to_spoke`: in the hub VNet, `remote_virtual_network_id` is the ID of
  the spoke.
- `spoke_to_hub`: in the VNet of the spoke (`each.value.vnet_name`),
  `remote_virtual_network_id` is the ID of the hub.

The names come from one naming module each, with `for_each = module.spoke`
(`naming_peering_out` and `naming_peering_in`, names
`vpeer-cap-hub-to-<environment>-<number>` and
`vpeer-cap-<environment>-to-hub-<number>`). Set
`allow_virtual_network_access = true` and `allow_forwarded_traffic = false`.

Expected plan: `12 to add, 0 to change, 0 to destroy.` Four peerings are
created in Azure; the eight helper values of the four naming module
instances come on top.

#### Merge request 3: private DNS

In `variables.tf`, add the variable `dns_zone_name` (default
`course.internal`). Create `azurerm_private_dns_zone` and, per VNet, one
`azurerm_private_dns_zone_virtual_network_link`. A `locals` map with the
keys `hub`, `nonprod`, `prod` and `for_each` over this map keeps the code
short. Set `registration_enabled = false`.

Expected plan: `4 to add, 0 to change, 0 to destroy.` One zone and three
links, all in Azure.

### Review questions

- What happens if only the peering from the hub to the spoke exists?
- Why do the spokes have no direct connection, and what would traffic from
  `nonprod` to `prod` need?
- Why would a spoke with `10.50.0.0/24` prevent the peering?
- Why does each VNet need its own link to the DNS zone?
- Why is the group name fixed in the code in `participant.tf` and not in a
  variable?

### Wrap-up

Your resources stay in place until the trainer tears them down. Do not run
`tofu destroy`.
