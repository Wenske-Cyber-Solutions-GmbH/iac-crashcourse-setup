terraform {
  required_version = ">= 1.6"
}

# State after steps 4 and 5: new text, new trigger value.
resource "terraform_data" "greeting" {
  input            = "Hello again"
  triggers_replace = ["version-2"]
}

output "greeting" {
  value = terraform_data.greeting.output
}
