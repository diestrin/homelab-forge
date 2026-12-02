# Proxied CNAMEs for each explicit public hostname → tunnel.
# Universal SSL covers apex + *.diegobarahona.com (one label). Multi-level
# names (media.localpower…) are still valid as *explicit* proxied hostnames;
# Cloudflare issues per-hostname edge certs for proxied records. A wildcard
# DNS/tunnel rule for *.localpower.diegobarahona.com is intentionally NOT
# managed here (would need Advanced Certificate Manager for a matching cert).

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
