# Terraform >= 1.5 import blocks. Fill dns_record_ids (and zone_id) before
# `terraform plan` will successfully import DNS. Tunnel/config IDs are known.

import {
  to = cloudflare_zero_trust_tunnel_cloudflared.public
  id = "${var.cloudflare_account_id}/${var.tunnel_id}"
}

import {
  to = cloudflare_zero_trust_tunnel_cloudflared_config.public
  id = "${var.cloudflare_account_id}/${var.tunnel_id}"
}

# DNS imports are generated per hostname when var.dns_record_ids is populated.
# Example after scripts/import.sh discovers IDs:
#
# import {
#   to = cloudflare_dns_record.public["localpower.diegobarahona.com"]
#   id = "<zone_id>/<record_id>"
# }

import {
  for_each = var.dns_record_ids
  to       = cloudflare_dns_record.public[each.key]
  id       = "${var.cloudflare_zone_id}/${each.value}"
}

import {
  to = tailscale_acl.tailnet
  id = "acl"
}

# Optional OAuth client import (only when manage_tailscale_oauth_client=true).
# import {
#   to = tailscale_oauth_client.operator[0]
#   id = "k…CNTRL"
# }
