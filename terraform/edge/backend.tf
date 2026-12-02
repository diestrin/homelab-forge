# Default: local state (gitignored). Prefer migrating to Garage S3 once a
# dedicated bucket + Vault credentials exist — keep backend secrets out of git.
#
# Migrate (example; fill via -backend-config files from Vault, never commit):
#
#   terraform {
#     backend "s3" {}
#   }
#
#   terraform init -migrate-state \
#     -backend-config="bucket=forge-terraform" \
#     -backend-config="key=edge/terraform.tfstate" \
#     -backend-config="region=garage" \
#     -backend-config="endpoint=https://s3.localpower.diegobarahona.com" \
#     -backend-config="skip_credentials_validation=true" \
#     -backend-config="skip_requesting_account_id=true" \
#     -backend-config="skip_metadata_api_check=true" \
#     -backend-config="skip_region_validation=true" \
#     -backend-config="use_path_style=true" \
#     -backend-config="access_key=…" \
#     -backend-config="secret_key=…"
#
# HTTP backend is also fine if a private forge endpoint stores state with
# auth headers supplied at init time (again: not in git).

terraform {
  backend "local" {
    path = "terraform.tfstate"
  }
}
