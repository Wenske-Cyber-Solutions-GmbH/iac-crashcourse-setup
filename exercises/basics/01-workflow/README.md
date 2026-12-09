# Exercise 1: The workflow

## Goal

You learn the commands you need all day: `init`, `fmt`, `validate`,
`plan`, `apply` and `destroy`. You also read the three symbols in the plan:
`+` (create), `~` (change) and `-/+` (replace).

This exercise needs no Azure and no sign-in. The resource `terraform_data`
is built into OpenTofu and exists only in the file `terraform.tfstate` in
your folder. Time: about 15 minutes.

## What you do

All commands run in the folder `basics/01-workflow/start`. The file
`main.tf` is complete; at first you do not need to enter anything.

1. Change to the folder: `cd basics/01-workflow/start`
2. Prepare the folder: `tofu init`
3. Format the code: `tofu fmt`
4. Check the code: `tofu validate`
5. Look at the plan: `tofu plan`
6. Create the resource: `tofu apply`. Read the plan and answer with `yes`.
7. Open the new file `terraform.tfstate` and look for the text
   `Hello from exercise 1` in it.
8. In `main.tf`, change the text at `input` from `"Hello from exercise 1"`
   to `"Hello again"` and save.
9. Plan: `tofu plan`
10. In `main.tf`, change the value at `triggers_replace` from `"version-1"`
    to `"version-2"` and save.
11. Plan: `tofu plan`
12. Delete the resource: `tofu destroy`, then `yes`.

Steps 9 and 11 only plan. Nothing is applied. What the file looks like
after step 10 is in `solution/main.tf`.

## Expected result

Only the important lines of the output are shown here.

Step 2, `tofu init`:

```text
- terraform.io/builtin/terraform is built in to OpenTofu

OpenTofu has been successfully initialized!
```

Step 3, `tofu fmt`: no output. The code is already formatted. If `fmt`
changes a file, it prints its name.

Step 4, `tofu validate`:

```text
Success! The configuration is valid.
```

Step 5, `tofu plan`:

```text
  # terraform_data.greeting will be created
  + resource "terraform_data" "greeting" {
      + id               = (known after apply)
      + input            = "Hello from exercise 1"
      + output           = (known after apply)
      + triggers_replace = [
          + "version-1",
        ]
    }

Plan: 1 to add, 0 to change, 0 to destroy.
```

Step 6, `tofu apply` after `yes`:

```text
Apply complete! Resources: 1 added, 0 changed, 0 destroyed.

Outputs:

greeting = "Hello from exercise 1"
```

The file `terraform.tfstate` is now in the folder.

Step 9, the text is changed:

```text
  # terraform_data.greeting will be updated in-place
  ~ resource "terraform_data" "greeting" {
        id               = "<id>"
      ~ input            = "Hello from exercise 1" -> "Hello again"
      ~ output           = "Hello from exercise 1" -> (known after apply)
        # (1 unchanged attribute hidden)
    }

Plan: 0 to add, 1 to change, 0 to destroy.
```

Step 11, the value at `triggers_replace` is changed:

```text
  # terraform_data.greeting must be replaced
-/+ resource "terraform_data" "greeting" {
      ~ id               = "<id>" -> (known after apply)
      ~ input            = "Hello from exercise 1" -> "Hello again"
      ~ output           = "Hello from exercise 1" -> (known after apply)
      ~ triggers_replace = [
          - "version-1",
          + "version-2",
        ]
    }

Plan: 1 to add, 0 to change, 1 to destroy.
```

The changed text from step 8 shows up here again. That is correct: a plan
compares the code with the state, not with the last plan. Step 9 applied
nothing.

Step 12, `tofu destroy` after `yes`:

```text
Plan: 0 to add, 0 to change, 1 to destroy.
...
Destroy complete! Resources: 1 destroyed.
```

Where it says `<id>`, you see a random identifier.

## If something goes wrong

- The terminal does not know `tofu` (`command not found` or "The term is
  not recognized"). Close the terminal, open a new one and check with
  `tofu version`. The installation is described in `setup/README.md`.
- `Error: No configuration files` appears. You are in the wrong folder.
  Change to `basics/01-workflow/start`, where `main.tf` is.
- `Apply cancelled.` appears. You typed something other than `yes`;
  OpenTofu accepts only exactly that word. Run `tofu apply` again.
- Step 9 shows `No changes.`. The change in `main.tf` is not saved. Save
  the file and plan again.
