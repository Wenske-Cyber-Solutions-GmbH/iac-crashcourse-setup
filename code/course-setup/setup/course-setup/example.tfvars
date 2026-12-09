# Placeholders only. Copy to course.tfvars and fill in.
location = "swedencentral"

# 00 is the trainer's test participant.
participants = ["00", "01", "02", "03", "04", "05", "06", "07", "08", "09", "10", "11", "12"]

# Object IDs from setup/entra/course_accounts.sh (or invite_guests.sh).
participant_object_ids = {
  "01" = "<entra-object-id-participant-01>"
  "02" = "<entra-object-id-participant-02>"
  "03" = "<entra-object-id-participant-03>"
  "04" = "<entra-object-id-participant-04>"
  "05" = "<entra-object-id-participant-05>"
  "06" = "<entra-object-id-participant-06>"
  "07" = "<entra-object-id-participant-07>"
  "08" = "<entra-object-id-participant-08>"
  "09" = "<entra-object-id-participant-09>"
  "10" = "<entra-object-id-participant-10>"
  "11" = "<entra-object-id-participant-11>"
  "12" = "<entra-object-id-participant-12>"
}

budget_per_group      = 10
budget_contact_emails = ["<contact@example.com>"]

# Never set allow_destroy_with_contents here, only on the teardown command.
