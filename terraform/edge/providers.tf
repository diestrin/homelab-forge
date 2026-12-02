# Credentials via environment / Vault helper — never commit tokens.
#
# Cloudflare (preferred):
#   CLOUDFLARE_API_TOKEN  — from Vault secret/forge/cloudflare api_token
# Optional overrides: CLOUDFLARE_ACCOUNT_ID
#
# Tailscale (preferred):
#   TAILSCALE_OAUTH_CLIENT_ID / TAILSCALE_OAUTH_CLIENT_SECRET
#   from Vault secret/forge/tailscale-terraform (auto via scripts/vault-env.sh)
#   (k8s operator uses secret/forge/tailscale — insufficient for ACL)
# Optional: TAILSCALE_TAILNET (defaults to "-" = the OAuth client's tailnet)
# Optional: FORGE_VAULT_TAILSCALE_PATH to override the Vault path
#
# Load with: ./scripts/vault-env.sh

provider "cloudflare" {
  # api_token read from CLOUDFLARE_API_TOKEN when unset here
}

provider "tailscale" {
  # oauth_client_id / oauth_client_secret from env when unset here
  tailnet = var.tailscale_tailnet
}
