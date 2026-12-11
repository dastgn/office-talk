# Credentials come from the environment (AWS_PROFILE in your shell).
# Never set a profile, access keys or an account ID in this repo.
provider "aws" {
  region = "eu-west-2"

  default_tags {
    tags = {
      project = "office-talk"
    }
  }
}
