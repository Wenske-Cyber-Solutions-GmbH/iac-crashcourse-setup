# Exercise 4: Reading plans

## Goal

You read five real plans and decide whether you would approve them. The
plans are real. The subscription ID is replaced by `<subscription-id>`, and
some files are shortened.

This exercise needs no Azure and no commands. You work in pairs. Time:
about 15 minutes.

## What you do

| File | What happened before |
| --- | --- |
| `plan-1.txt` | The code is in a new folder, there is no state yet. |
| `plan-2.txt` | Someone changed the value of a tag. |
| `plan-3.txt` | Someone changed the suffix for the names. |
| `plan-4.txt` | Someone is cleaning up (only the end of the output). |
| `plan-5.txt` | The code moved into a module, prod was added (shortened). |

1. Open `basics/04-reading-plans/plan-1.txt`.
2. Read the last line first, the one that starts with `Plan:`.
3. Work out in pairs: what happens in Azure?
4. Work out in pairs: would you approve the plan?
5. Repeat steps 2 to 4 for `plan-2.txt` to `plan-5.txt`. Plan for about
   three minutes per plan.
6. Compare your answers with `solution/answers.md`.

Four places help you read:

- The last line. Do the numbers fit what was changed?
- Every `-/+` and every `-`. What disappears, and what depends on it?
- The reason for a replacement. OpenTofu marks it with
  `# forces replacement`.
- `has moved`. This only changes the address in the state, not Azure.

## Expected result

The last lines of the five files:

```text
plan-1.txt  Plan: 4 to add, 0 to change, 0 to destroy.
plan-2.txt  Plan: 0 to add, 2 to change, 0 to destroy.
plan-3.txt  Plan: 2 to add, 0 to change, 2 to destroy.
plan-4.txt  Plan: 0 to add, 0 to change, 4 to destroy.
plan-5.txt  Plan: 9 to add, 0 to change, 0 to destroy.
```

In `plan-4.txt` the line is at the top, with the question before the deletion below it.

Two of the five plans delete something in Azure: plan 3 replaces two
resources because their name changes (`-/+`, `must be replaced`). Plan 4
deletes all four objects. For these two, stop and check before you approve.
Plans 1, 2 and 5 delete nothing. Plan 5 looks big, but `has moved` only
changes addresses in the state.

The detailed answers are in `solution/answers.md`.

## If something goes wrong

- You find no resources in `plan-4.txt`. The file is only the end of the
  output of `tofu destroy`. You can work out the four objects from the
  outputs and from plan 1.
- `(known after apply)` confuses you. Azure only knows this value after
  creation, for example the ID. It does not matter for your decision.
- You do not know what `random_string` creates in Azure. Nothing: these are
  helper values of the naming module. They exist only in the state.
