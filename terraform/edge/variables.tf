variable "cloudflare_account_id" {
  type        = string
  description = "Cloudflare account ID that owns the Zero Trust tunnel."
  default     = "884d9115d0b7a1175c0712d86f23ec37"
}

variable "cloudflare_zone_id" {
  type        = string
  description = "Cloudflare zone ID for diegobarahona.com (dashboard → zone Overview)."
}

variable "cloudflare_zone_name" {
  type        = string
  description = "DNS zone name."
  default     = "diegobarahona.com"
}

variable "tunnel_id" {
  type        = string
  description = "Existing Cloudflare Tunnel UUID (already created; import this)."
  default     = "cff7eb98-4b08-439b-80ae-84315c4f1676"
}

variable "tunnel_name" {
  type        = string
  description = "Friendly name of the existing Zero Trust tunnel."
  default     = "homelab-forge-public"
}

variable "traefik_origin" {
  type        = string
  description = "In-cluster Traefik HTTP origin for all public hostnames."
  default     = "http://traefik.kube-system.svc.cluster.local:80"
}

variable "public_hostnames" {
  type        = list(string)
  description = <<-EOT
    Explicit public hostnames for the tunnel + proxied DNS CNAMEs.
    Do NOT use a multi-level wildcard (*.localpower.diegobarahona.com):
    Cloudflare Universal SSL covers the apex and one label (*.diegobarahona.com)
    only. Multi-level wildcards need Advanced Certificate Manager. Manage each
    family/demo hostname explicitly instead.
  EOT
  # Single-label under the apex so Universal SSL (*.diegobarahona.com) covers
  # edge TLS. Do not put multi-label *.localpower… names here.
  default = [
    "localpower.diegobarahona.com",
    "media.diegobarahona.com",
    "requests.diegobarahona.com",
    "obico.diegobarahona.com",
    "gbrain.diegobarahona.com",
    "s3.diegobarahona.com",
    "s3-lan.diegobarahona.com",
  ]
}

variable "dns_record_ids" {
  type        = map(string)
  description = <<-EOT
    Map of public hostname → existing Cloudflare DNS record ID for import.
    Populate after listing records with the API (see scripts/import.sh).
    Empty map skips DNS import blocks (resources still defined for apply).
  EOT
  default     = {}
}

variable "tailscale_tailnet" {
  type        = string
  description = "Tailnet name for the provider (\"-\" = OAuth client's tailnet)."
  default     = "-"
}

variable "manage_tailscale_oauth_client" {
  type        = bool
  description = <<-EOT
    When true, manage a Tailscale OAuth client in Terraform. Default false:
    the k8s operator client lives in Vault (secret/forge/tailscale) and is the
    same credential Terraform uses — managing it here is chicken-and-egg and
    import does not return the client secret. Set true only with a separate
    admin credential if you intentionally want TF to own an OAuth client.
  EOT
  default     = false
}

variable "tailscale_oauth_client_id" {
  type        = string
  description = "Existing OAuth client ID to import when manage_tailscale_oauth_client is true."
  default     = ""
  sensitive   = true
}
