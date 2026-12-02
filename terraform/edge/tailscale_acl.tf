# Tailnet policy file (ACLs / grants / tagOwners).
#
# WARNING: this resource replaces the entire policy file on apply. Always
# `terraform import` first, then merge any extra dashboard rules into
# acl.hujson before the first apply. The OAuth client in Vault today has
# scopes devices:core auth_keys services — ACL read/write needs an ACL-capable
# credential (extend the OAuth client or use a temporary API key).

resource "tailscale_acl" "tailnet" {
  acl = file("${path.module}/acl.hujson")

  # Keep false so a missing import cannot wipe the live policy.
  overwrite_existing_content = false
  reset_acl_on_destroy       = false
}

# Optional: manage an OAuth client in Terraform. Off by default — see variables.

resource "tailscale_oauth_client" "operator" {
  count = var.manage_tailscale_oauth_client ? 1 : 0

  description = "homelab-forge-k8s-operator"
  scopes      = ["devices:core", "auth_keys", "services"]
  tags        = ["tag:k8s-operator"]

  lifecycle {
    prevent_destroy = true
  }
}
