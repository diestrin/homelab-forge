output "tunnel_id" {
  description = "Cloudflare Tunnel UUID."
  value       = cloudflare_zero_trust_tunnel_cloudflared.public.id
}

output "tunnel_cname" {
  description = "CNAME target for proxied public hostnames."
  value       = local.tunnel_cname
}

output "public_hostnames" {
  description = "Explicit public hostnames managed for the tunnel + DNS."
  value       = var.public_hostnames
}

output "traefik_origin" {
  description = "Tunnel origin service URL."
  value       = var.traefik_origin
}
