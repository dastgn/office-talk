terraform {
  required_version = ">= 1.17"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }

  # No backend block yet: state is local (and git-ignored) until the
  # remote-state decision is recorded in docs/decisions.md.
}
