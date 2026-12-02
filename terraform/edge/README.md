# Terraform — edge access (Cloudflare + Tailscale)

Manages **public** Cloudflare Tunnel DNS/routes and **mesh** Tailscale policy
for homelab-forge hybrid access (#117 / #118 / #119). Connector Deployment and
Tailscale Operator stay GitOps under `k8s/` (ADR-008); this root owns the
vendor-side edge objects.

Related: [ADR-019](../../docs/decisions/ADR-019-terraform-edge.md),
[cloudflare-tunnel.md](../../docs/runbooks/cloudflare-tunnel.md),
[tailscale-admin-apps.md](../../docs/runbooks/tailscale-admin-apps.md),
[vault.md](../../docs/runbooks/vault.md).

## Why explicit hostnames (not `*.localpower`)

Cloudflare **Universal SSL** (Free) covers the zone apex and **one** DNS label
(`diegobarahona.com`, `*.diegobarahona.com`). A multi-level wildcard such as
`*.localpower.diegobarahona.com` needs **Advanced Certificate Manager**.

This module therefore manages **explicit** public names only:

| Hostname | App |
| --- | --- |
| `localpower.diegobarahona.com` | forge-site |
| `media.localpower.diegobarahona.com` | Jellyfin |
| `requests.localpower.diegobarahona.com` | Seerr |
| `obico.localpower.diegobarahona.com` | Obico (non-admin) |
| `gbrain.localpower.diegobarahona.com` | gbrain |
| `s3.localpower.diegobarahona.com` | Garage |

Proxied multi-label hostnames still get edge certificates as **individual**
proxied names; we just do not rely on a multi-level wildcard cert/DNS rule.

PR previews (`pr-<n>.localpower…`) need ACM, Total TLS coverage checks, or a
single-label naming scheme — out of scope for the wildcard omission here. See
[forge-site-preview.md](../../docs/runbooks/forge-site-preview.md).

Do **not** publish Arr, Grafana, Vault, or Argo on this tunnel.

## Layout

| Path | Role |
| --- | --- |
| `cloudflare_tunnel.tf` | Existing tunnel `cff7eb98-…` + public hostname config → Traefik `:80` |
| `cloudflare_dns.tf` | Proxied CNAMEs → `<tunnel-id>.cfargotunnel.com` |
| `tailscale_acl.tf` / `acl.hujson` | tagOwners + grants for k8s operator / admin |
| `imports.tf` | Import blocks for existing CF + Tailscale objects |
| `scripts/vault-env.sh` | Export provider creds from Vault |
| `scripts/import.sh` | Discover DNS IDs; print credential gaps |

## Secrets (never commit)

| Env / Vault | Path / key | Use |
| --- | --- | --- |
| `CLOUDFLARE_API_TOKEN` | `secret/forge/cloudflare` → `api_token` | Terraform Cloudflare provider |
| (k8s only) | `secret/forge/cloudflare` → `tunnel_token` | `cloudflared` ExternalSecret |
| `TAILSCALE_OAUTH_CLIENT_ID` / `_SECRET` | `secret/forge/tailscale` → `oauth_client_id` / `oauth_client_secret` | Terraform Tailscale provider (+ k8s operator) |

```bash
kubectl -n forge-system port-forward svc/vault 8200:8200 &
export VAULT_ADDR=http://127.0.0.1:8200
export VAULT_TOKEN="$(cat /media/diestrin/data/secrets/vault/root.token)"

# One-time: add API token beside existing tunnel_token
vault kv patch secret/forge/cloudflare api_token='…'

cd terraform/edge
cp terraform.tfvars.example terraform.tfvars   # set cloudflare_zone_id
source ./scripts/vault-env.sh
terraform init
./scripts/import.sh
```

## State backend

No prior forge Terraform pattern. Default is **local** state (`terraform.tfstate`,
gitignored). Prefer **Garage S3** (ADR-015) with credentials from Vault passed
via `terraform init -backend-config=…` — see comments in `backend.tf`. Do not
put access keys in git.

## Import existing resources

Known IDs (already created):

| Resource | Import ID |
| --- | --- |
| Tunnel | `884d9115d0b7a1175c0712d86f23ec37/cff7eb98-4b08-439b-80ae-84315c4f1676` |
| Tunnel config | same `account_id/tunnel_id` |
| DNS records | `zone_id/record_id` (discover with `./scripts/import.sh`) |
| Tailscale ACL | `acl` |

`imports.tf` encodes these as import blocks. After filling `dns_record_ids` in
`terraform.tfvars`, `terraform plan` performs the imports.

Classic one-liners (same IDs):

```bash
terraform import 'cloudflare_zero_trust_tunnel_cloudflared.public' \
  '884d9115d0b7a1175c0712d86f23ec37/cff7eb98-4b08-439b-80ae-84315c4f1676'
terraform import 'cloudflare_zero_trust_tunnel_cloudflared_config.public' \
  '884d9115d0b7a1175c0712d86f23ec37/cff7eb98-4b08-439b-80ae-84315c4f1676'
terraform import 'cloudflare_dns_record.public["localpower.diegobarahona.com"]' \
  '<zone_id>/<record_id>'
terraform import tailscale_acl.tailnet acl
```

### Credential gates (agent status)

| Provider | Vault today | Import runnable? |
| --- | --- | --- |
| Cloudflare | `tunnel_token` only — **no** `api_token` | **No** — Diego must add `api_token` |
| Tailscale | OAuth id/secret present; scopes `devices:core auth_keys services` | **ACL no** — needs policy/ACL scopes |

Until those exist, stop after committing this tree; do not guess tokens.

## Tailscale ACL caution

`tailscale_acl` **replaces the entire policy file**. Import first, export the
live ACL, merge into `acl.hujson`, then plan. `overwrite_existing_content` stays
`false`. OAuth client management defaults **off** (`manage_tailscale_oauth_client`)
so Vault remains source of truth for the k8s operator client.

## Related

- Parent epic: GitHub #117
- Cloudflare tunnel GitOps: `k8s/platform/cloudflare-tunnel/`
- Tailscale operator GitOps: `k8s/platform/tailscale-operator/`
