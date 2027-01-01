# infra

- `caddy/Caddyfile`: the local front door used by `docker-compose.yml`. A production Caddyfile comes with the deploy chunk.
- `versions.tf`, `providers.tf`: the Terraform root for AWS in eu-west-2 (plan §8). It only configures the provider so far; nothing has been provisioned. The resources come in phase 1, just after basic live chat.

## Terraform

You need Terraform 1.17 or newer and an AWS CLI profile for the project. Credentials come from your shell, never from the repo: no profile name, access key or account ID is written in any `.tf` file.

```sh
export AWS_PROFILE=officetalk   # PowerShell: $env:AWS_PROFILE = "officetalk"
cd infra
terraform fmt -recursive
terraform init -backend=false   # downloads the provider, no AWS calls
terraform validate
```

`terraform plan` and `terraform apply` talk to the real account. Run them only by hand, with the owner's say-so.

Every resource gets the tag `project = "office-talk"` through the provider's `default_tags`.

### What's committed and what isn't

- Commit `*.tf` and `.terraform.lock.hcl`, which pins provider versions and hashes for Windows, Linux and macOS. After a provider upgrade, refresh it with `terraform providers lock -platform=windows_amd64 -platform=linux_amd64 -platform=darwin_arm64`.
- `infra/.gitignore` keeps out `.terraform/`, state files, `*.tfvars`, saved plans, `backend.hcl` and crash logs. They can hold secrets, so never add them with `git add -f`.

State is local for now, because there are no resources yet. Remote state (S3) is still to be decided; see `docs/decisions.md`.
