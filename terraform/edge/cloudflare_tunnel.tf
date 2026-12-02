# Existing Zero Trust tunnel (created in dashboard / #118). Import — do not
# recreate (recreation mints a new token and breaks cloudflared in-cluster).

resource "cloudflare_zero_trust_tunnel_cloudflared" "public" {
  account_id = var.cloudflare_account_id
  name       = var.tunnel_name
  config_src = "cloudflare"

  lifecycle {
    prevent_destroy = true
  }
}

# Public hostname routes → Traefik HTTP origin (edge TLS / Universal SSL).
# Explicit hostnames only — see variables.public_hostnames and README.

resource "cloudflare_zero_trust_tunnel_cloudflared_config" "public" {
  account_id = var.cloudflare_account_id
  tunnel_id  = cloudflare_zero_trust_tunnel_cloudflared.public.id

  config = {
    ingress = local.tunnel_ingress
  }
}
