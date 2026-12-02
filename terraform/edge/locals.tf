locals {
  tunnel_cname = "${var.tunnel_id}.cfargotunnel.com"

  # Catch-all required by Cloudflare tunnel configs.
  tunnel_ingress = concat(
    [
      for host in var.public_hostnames : {
        hostname = host
        service  = var.traefik_origin
      }
    ],
    [
      {
        service = "http_status:404"
      }
    ]
  )
}
