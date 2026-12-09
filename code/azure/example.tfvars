# Copy to terraform.tfvars (git-ignored) and replace the placeholders.

subscription_id = "<sandbox-subscription-id>"
admin_cidrs     = ["<your-public-ip>/32"]
ssh_public_key  = "<contents of your OpenSSH public key file>"
dns_label       = "<unique-label>"

# Required: the sandbox has no spending limit.
budget_amount         = 0 # replace with your monthly amount; 0 is rejected on purpose
budget_contact_emails = ["<address>"]

# Public certificates of the runner service principals, by role (plan, apply).
# Public PEM only; the private keys are created on the runner VM (README, section 7).
runner_sp_certificates = {}
