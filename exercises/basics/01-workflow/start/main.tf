terraform {
  required_version = ">= 1.6"
}

# terraform_data is built into OpenTofu: no provider download, no Azure login.
resource "terraform_data" "greeting" {
  input            = "Hello from exercise 1"
  triggers_replace = ["version-1"]
}

output "greeting" {
  value = terraform_data.greeting.output
}
