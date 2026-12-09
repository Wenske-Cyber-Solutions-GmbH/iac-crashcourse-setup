# Exercise 6: A change through a merge request

## Goal

You change your code in the shared GitLab project through a merge request:
you add a tag, see a check fail, fix the error and read the plan. The
trainer does the merge and the apply.

This exercise is optional. You need your GitLab account `course-<number>`.
Your folder in the project `iac-course/azure-infra-course` is called
`terraform-<number>/`. Change only files in this folder. Time: about 30
minutes.

## What you do

1. In the browser, open the project `iac-course/azure-infra-course` and
   sign in as `course-<number>`.
2. Open the Web IDE: on the project page, `Code > Web IDE`. It opens in a
   new tab.
3. On the left, open the file `terraform-<number>/main.tf`.
4. In the `locals` block under `tags`, add this line, exactly like this,
   without spaces around the `=`:

   ```text
       purpose="course"
   ```

5. On the left, open the `Source Control` view. Enter `Add purpose tag` as
   the message and click `Commit and push to 'main'`.
6. GitLab says you are not allowed to push to `main`. Click
   `Create new branch`, enter `ex6-<number>` and press Enter.
7. In the message at the bottom right, click `Create MR`, and in the new
   tab click `Create merge request`. The title `Add purpose tag` is already
   there.
8. In the merge request, open the `Pipelines` tab and there the red job
   `fmt_terraform-<number>`. Read the output.
9. Go back to the tab with the Web IDE. Align the line like the lines above
   it, so the `=` signs line up:

   ```text
       purpose     = "course"
   ```

10. Commit again through `Source Control`, this time with the message
    `Align purpose tag`. The button now says
    `Commit and push to 'ex6-<number>'`.
11. Wait until the pipeline is green. In the merge request, open the
    `Reports` tab and there `Terraform`. Read the numbers.
12. Tell the trainer that your merge request is ready. Do not push anything
    more to the branch after that.
13. The trainer merges and starts the apply. Afterwards, in the pipeline on
    `main`, open the job `plan_terraform-<number>` and read the last line
    with `Plan:`.
14. Check in the portal in `rg-course-<number>`: the network and the NSG
    have the tag `purpose` with the value `course`.

## Expected result

The outputs show the number 00.

Step 8, output of `fmt_terraform-00`:

```text
$ tofu fmt -check -recursive -diff 'terraform-00'
terraform-00/main.tf
--- old/terraform-00/main.tf
+++ new/terraform-00/main.tf
@@ -15,7 +15,7 @@
     managed_by  = "opentofu"
     course      = "iac-crash-course"
     participant = "00"
-    purpose="course"
+    purpose     = "course"
   }
 }
...
ERROR: Job failed: exit code 3
```

The pipeline stops here: `plan_terraform-00` and the jobs after it do not
start.

Step 11, `Reports` tab:

```text
Reported Resource Changes: 0 to add, 2 to change, 0 to delete
```

At the end of the job `plan_terraform-<number>` in the merge request, the same thing is shown:

```text
Plan: 0 to add, 2 to change, 0 to destroy.
```

The new tag changes two resources, the network and the NSG. Nothing is
deleted.

Step 13, job `plan_terraform-<number>` on `main`:

```text
Plan: 0 to add, 2 to change, 0 to destroy.
```

## If something goes wrong

- `fmt_terraform-<number>` stays red after step 10. A line is still not
  aligned. The output of the job shows with `-` and `+` how the line should
  look.
- The plan shows `to add` instead of `2 to change`. Your folder has never
  been applied on `main`. Ask the trainer.
- The plan shows a number greater than 0 at `to destroy`. Contact the
  trainer.
