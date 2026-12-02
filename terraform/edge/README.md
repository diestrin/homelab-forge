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
| `TAILSCALE_OAUTH_CLIENT_ID` / `_SECRET` | **`secret/forge/tailscale-terraform`** (preferred) → `oauth_client_id` / `oauth_client_secret` | Terraform Tailscale provider / ACL (`policy_file`) |
| (k8s only) | `secret/forge/tailscale` | Kubernetes Operator OAuth — **not** enough for ACL import |

Create the Cloudflare API token **before** storing it (exact dashboard permissions below).
Then:

```bash
kubectl -n forge-system port-forward svc/vault 8200:8200 &
export VAULT_ADDR=http://127.0.0.1:8200
export VAULT_TOKEN="$(cat /media/diestrin/data/secrets/vault/root.token)"

# One-time: add API token beside existing tunnel_token (never commit the value)
vault kv patch secret/forge/cloudflare api_token='…'

cd terraform/edge
cp terraform.tfvars.example terraform.tfvars   # set cloudflare_zone_id

# MUST source (do not run as ./scripts/vault-env.sh). Missing api_token only
# warns — it must not close the terminal. The helper restores shell options so
# it cannot leave `set -e` on your interactive session.
source ./scripts/vault-env.sh

terraform init
./scripts/import.sh
```

### Cloudflare API token permissions (create this first)

Resources this root manages: `cloudflare_zero_trust_tunnel_cloudflared`,
`cloudflare_zero_trust_tunnel_cloudflared_config`, `cloudflare_dns_record`.
It does **not** manage Zone Settings, SSL/TLS packs, Access apps, or WAF.

In the Cloudflare dashboard → **My Profile** → **API Tokens** →
**Create Token** → **Create Custom Token**:

| Permission row (dashboard) | Access | Why |
| --- | --- | --- |
| **Account** → **Cloudflare Tunnel** | **Edit** | Import/update tunnel `cff7eb98-…` + public hostname config |
| **Zone** → **DNS** | **Edit** | Import/update proxied CNAMEs for explicit public hostnames |

**Resource scoping (least privilege):**

| Resource filter | Value |
| --- | --- |
| **Account Resources** | Include → the account that owns the tunnel (account id `884d9115d0b7a1175c0712d86f23ec37`) |
| **Zone Resources** | Include → **Specific zone** → `diegobarahona.com` (do not use “All zones”) |

Optional (not required for this stack): **Zone** → **Zone** → **Read** if you want
to resolve the zone id via API instead of copying it from the zone Overview page.

Do **not** grant Account **Zero Trust Edit**, Access apps, Workers, or Billing —
unused here and broader than needed. Permission group names in the API catalog
are `Cloudflare Tunnel Edit` and `DNS Write`; the custom-token UI labels them
**Edit** under Cloudflare Tunnel / DNS (same grants Cloudflare documents for
Tunnel + DNS automation).

Token name suggestion: `homelab-forge-terraform-edge`. Store only in Vault as
`api_token` next to `tunnel_token`.

**403 on DNS list while tunnel IDs still print:** the token is usually valid for
**Account → Cloudflare Tunnel** but **Zone Resources** omit `diegobarahona.com`
(or **Zone → DNS → Edit** was never added). `./scripts/import.sh` will print the
Cloudflare error `code`/`message` and how many zones the token can see (often
`0`). Edit or recreate the Custom Token with **both** permission rows and a
Zone Resources include for `diegobarahona.com`, then
`vault kv patch secret/forge/cloudflare api_token='…'` and re-`source`
`vault-env.sh`. Do not paste token values into git or chat.

**Workaround:** put known DNS record IDs in `terraform.tfvars` `dns_record_ids`
(see `terraform.tfvars.example`). When that map is non-empty, `import.sh`
**skips** `GET /zones/.../dns_records` so a Zone-DNS 403 does not block
importing records you already know (e.g. `localpower`).

### Wildcard vs explicit hostnames

Live DNS currently has:

| Name | Record id | In Terraform? |
| --- | --- | --- |
| `localpower.diegobarahona.com` | `c3282cbef275bddf02a1cdb16dc70d1b` | Yes — import |
| `*.localpower.diegobarahona.com` | `b618ace0942788d021e54ea642db6b7e` | **No** — leave in CF until ACM / preview naming decision |
| `media` / `requests` / `obico` / `gbrain` / `s3`.localpower… | *(none yet)* | Apply will **create** explicit CNAMEs once Zone DNS Edit works; do not invent import IDs |

This root intentionally does **not** manage the multi-level wildcard (Universal SSL
one-label limit). Until explicit records exist, those names resolve via the live
wildcard. After apply creates explicit CNAMEs, you can leave or later delete the
wildcard outside this module.

**Why `media.localpower…` fails today (2026-12-02):** DNS resolves (wildcard →
Cloudflare), Jellyfin Ingress exists, cloudflared is healthy, but:

1. **TLS:** Universal SSL covers `diegobarahona.com` / `*.diegobarahona.com` only.
   `media.localpower.diegobarahona.com` is two labels under the zone → browsers get
   `sslv3 alert handshake failure`. Fix: enable **Total TLS** / Advanced Certificate
   Manager for multi-level names, or rename to a single-label host
   (`media-localpower.diegobarahona.com`).
2. **Tunnel routes:** live tunnel public hostnames only list
   `localpower.diegobarahona.com` → Traefik; catch-all is `http_status:404`. So even
   with a valid cert, media would 404 until tunnel config adds an explicit hostname
   (this root’s planned update).

### Tailscale OAuth scopes (ACL / policy file)

`tailscale_acl` reads and writes the **entire** tailnet policy file. The k8s
operator client in Vault today typically has only:

| Dashboard operation | Scope ID | Enough for `terraform/edge` ACL? |
| --- | --- | --- |
| Devices Core → Write | `devices:core` | No (operator only) |
| Auth Keys → Write | `auth_keys` | No |
| Services → Write | `services` | No |

**Required for ACL import/apply** ([trust credentials scopes](https://tailscale.com/kb/1623/trust-credentials)):

| Dashboard operation | Scope ID | Notes |
| --- | --- | --- |
| **Policy file** → **Write** | `policy_file` | Read + validate + modify ACL; includes `policy_file:read` |
| **Devices Core** → **Read** (min) | `devices:core:read` | Required companion when using `policy_file` |
| **Devices Posture Attributes** → **Write** (or Read if only importing) | `devices:posture_attributes` / `devices:posture_attributes:read` | Required companion per Tailscale docs |

Legacy scope name `acl` / `acl:read` is equivalent on older credentials; prefer
`policy_file` on new trust credentials.

**Recommended:** create a **separate** OAuth client for Terraform (e.g.
`homelab-forge-terraform-edge`) with `policy_file` + companions above, and store
it at **`secret/forge/tailscale-terraform`** (keep `secret/forge/tailscale` for
the k8s operator: `tag:k8s-operator` + `devices:core` / `auth_keys` /
`services`). Do not enable Funnel-related scopes.

`scripts/vault-env.sh` **auto-detects** `secret/forge/tailscale-terraform` when
that secret exists (and reloads OAuth from it so a prior operator `source` does
not stick). Override or fall back:

```bash
# Force a path (optional)
export FORGE_VAULT_TAILSCALE_PATH=secret/forge/tailscale-terraform

# If you previously sourced the operator client into this shell:
unset TAILSCALE_OAUTH_CLIENT_ID TAILSCALE_OAUTH_CLIENT_SECRET
source ./scripts/vault-env.sh
```

Without `tailscale-terraform`, vault-env falls back to `secret/forge/tailscale`
and prints a warning — ACL import will HTTP 404 until the TF secret exists.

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
| DNS records | `zone_id/record_id` (from `dns_record_ids` or `./scripts/import.sh`) |
| Tailscale ACL | `acl` |

`imports.tf` encodes these as import blocks. Prefill `dns_record_ids` in
`terraform.tfvars` (localpower id is in the example). Hosts without an id are
omitted from import and created on apply. `terraform plan` runs the imports.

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
| Cloudflare | `tunnel_token` only — **no** `api_token` | **No** — mint token with permissions above, then patch Vault |
| Tailscale | OAuth id/secret present; scopes `devices:core auth_keys services` | **ACL no** — needs `policy_file` (+ companions) above |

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
