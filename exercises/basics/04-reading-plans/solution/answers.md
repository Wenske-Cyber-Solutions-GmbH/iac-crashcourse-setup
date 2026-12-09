# Exercise 4: Answers

| Plan | What happens | Decision |
| --- | --- | --- |
| 1 | Creates the NSG, the route table and two helper values. | Approve if the folder is new. |
| 2 | Changes a tag on both resources. Nothing is replaced. | Approve. |
| 3 | Replaces both resources because the name changes. New IDs. | Stop and check. |
| 4 | Deletes all four objects. The resource group stays. | Stop and check. |
| 5 | Moves nine entries in the state, creates nine for prod. | Approve if prod is wanted. |

## Plan 1

Four objects are created. Two of them are in Azure: `nsg-lab1-00` and
`route-lab1-00`. The other two are `random_string` of the naming module and
exist only in the state. Nothing is changed or deleted. Approve if the
folder is new and the names are right.

## Plan 2

The tag `course` changes on the NSG and on the route table from
`iac-crash-course` to `iac-crash-course-test`. Both stay, with the same IDs.
The `~` in front of the resource and in front of the changed line shows
this. Approve if the new value is wanted.

## Plan 3

Both resources are deleted and created again because their name changes:
`nsg-lab1-00` becomes `nsg-lab1x-00`. The line `# forces replacement` names
the reason. Afterwards both have new IDs. Everything that points to the old
IDs loses its connection, for example a subnet that is associated with the
NSG. Stop and check. Approve only if the new name is wanted and nothing
depends on the resources.

## Plan 4

This is the end of `tofu destroy`. All four objects of this code are
deleted: the NSG, the route table and the two helper values. The outputs
disappear with them. The resource group stays because the code only reads
it. OpenTofu asks first and warns: `There is no undo.` Stop and check.
Approve only if nobody needs the resources any more.

## Plan 5

Nine entries move into the module, among them the network and the subnets
of nonprod (`has moved to module.spoke["nonprod"]`). This only changes the
address in the state; nothing happens in Azure for it. For prod, nine new
objects are created: seven in Azure and two helper values. Nothing is
deleted. Approve if prod is wanted.

Without the `moved` blocks in the code, the same plan would delete nonprod
and create it again. A `moved` block names the old address under `from` and
the new one under `to`.
