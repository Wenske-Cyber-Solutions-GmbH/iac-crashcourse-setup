# IaC crash course: exercises

This repository contains the exercises of the one-day OpenTofu crash course.
In the course you work with the exercises in `basics/`. Each exercise stands
on its own: if you skip one, the next one still works.

Each exercise has a guide (`README.md`) with four sections: Goal, What you
do, Expected result and If something goes wrong. You find the given code in
`start/` and the finished state in `solution/`.

Laptop setup and the setup check are described in `setup/README.md`.

## Exercises in the course

| Folder | Content | Needs |
| --- | --- | --- |
| `basics/01-workflow/` | The workflow: init, plan, apply, destroy | OpenTofu only |
| `basics/02-first-resources/` | First resources in Azure | Azure |
| `basics/03-for-each/` | One more subnet with `for_each` | Azure |
| `basics/04-reading-plans/` | Read and judge five real plans | nothing |
| `basics/05-module/` | One module, used twice | Azure |
| `basics/06-merge-request/` | Change code through a merge request (optional) | GitLab |

## Going deeper in `extra/`

In `extra/` you write more code yourself. These exercises are optional, for
example to work through after the course.

| Folder | Content |
| --- | --- |
| `extra/01-first-deployment/` | Write `main.tf` yourself, change and replace in the plan |
| `extra/02-spoke-network/` | Spoke network with `for_each` and validation rules |
| `extra/03-state-in-gitlab/` | State in GitLab, drift, lock, `moved` |
| `extra/04-spoke-module/` | The spoke network as a module, without recreating it |
| `extra/06-capstone/` | Final exercise: hub and spoke in three merge requests |

Extras 2 to 4 build on each other. If you missed one, take over its
solution; how is described in the closing section of each exercise.

## Rules

- Every participant works only in their own resource group and with their
  own two-digit number.
- Credentials, state files and participant lists never go into Git.
- The exercises do not create resource groups; the group is read.
