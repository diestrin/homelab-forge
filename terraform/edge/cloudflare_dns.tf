# Proxied CNAMEs for each explicit public hostname → tunnel.
# Universal SSL covers apex + *.diegobarahona.com (one label). Public apps use
# single-label names (media.diegobarahona.com, …). Multi-level
# *.localpower.diegobarahona.com is intentionally NOT managed here.

resource "cloudflare_dns_record" "public" {
  for_each = toset(var.public_hostnames)

  zone_id = var.cloudflare_zone_id
  name    = each.value
  type    = "CNAME"
  content = local.tunnel_cname
  proxied = true
  ttl     = 1 # automatic when proxied
  comment = "homelab-forge edge tunnel (terraform/edge)"
}
