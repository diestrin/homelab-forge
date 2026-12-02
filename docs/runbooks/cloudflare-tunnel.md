# Cloudflare Tunnel (public HTTPS)

Expose public Ingress hostnames through **Cloudflare Tunnel** to in-cluster
**Traefik**, with HTTPS at the Cloudflare edge. Steady-state deploy is GitOps
(ADR-008). Related: GitHub #118, hybrid access plan, ADR-003 amendment.

> **Secrets:** Never commit tunnel tokens, API tokens, or account ids. Store the
> tunnel token (and Terraform `api_token`) in Vault only (`secret/forge/cloudflare`).
> Edge DNS + tunnel hostname config as code: [`terraform/edge/`](../../terraform/edge/)
> ([ADR-019](../decisions/ADR-019-terraform-edge.md)).

## Target path

```text
Internet → Cloudflare edge (HTTPS) → Cloudflare Tunnel
  → cloudflared (namespace cloudflare)
  → http://traefik.kube-system.svc.cluster.local:80
  → existing Ingress / NetworkPolicies / middlewares
```

**TLS model (chosen for #118):** edge TLS + **HTTP origin** to Traefik `web`.
Browsers see Cloudflare Universal SSL. Keep Let’s Encrypt / HTTP-01 during
dual-path (router 80/443 still open). After WAN ports close (#120), HTTP-01
renewals for migrated hosts will fail — that is expected; edge certs remain
authoritative. Origin CA or DNS-01 is a later option if end-to-end TLS inside
the tunnel is required.

## Public inventory (tunnel hostnames)

Configure these as Zero Trust **Public hostnames** on the same tunnel (service
URL for each: `http://traefik.kube-system.svc.cluster.local:80`). Prefer
**explicit** names managed by [`terraform/edge/`](../../terraform/edge/) — not a
multi-level `*.localpower` wildcard. Cloudflare **Universal SSL** covers the
apex and one label (`*.diegobarahona.com`); a `*.localpower.diegobarahona.com`
cert needs Advanced Certificate Manager.

| Hostname | App |
| --- | --- |
| `localpower.diegobarahona.com` | forge-site (canary first) |
| `media.diegobarahona.com` | Jellyfin |
| `requests.diegobarahona.com` | Seerr |
| `obico.diegobarahona.com` | Obico (non-admin; Traefik middleware still denies `/admin`) |
| `gbrain.diegobarahona.com` | gbrain |
| `s3.diegobarahona.com` | Garage public API |

PR previews (`pr-<n>.localpower…`): follow-up (ACM, Total TLS checks, or
single-label names) — see [forge-site-preview.md](./forge-site-preview.md). Do
**not** publish Arr UIs, Vault, Argo CD, or `s3.lan...` on this tunnel. Grafana
is mesh-only via Tailscale (#119).

## Operator steps (human — account / DNS / Vault)

Agents stop here for anything that needs Cloudflare login, API tokens, or
registrar/DNS changes. Exact checklist:

### A. Zone on Cloudflare (required for proxied HTTPS)

Today public names CNAME to No-IP / home WAN. Tunnel edge HTTPS needs the
names on a **Cloudflare zone** (orange-cloud / proxied), typically by adding
`diegobarahona.com` to the Cloudflare account and updating registrar
nameservers (or an equivalent supported partial setup).

1. Log in to the Cloudflare dashboard for the account that will own the tunnel.
2. Add or select the zone for `diegobarahona.com` (or the zone that holds
   `localpower...` records).
3. Complete nameserver cutover at the registrar if this is a new zone on CF.
4. Wait until the zone is **Active**.

### B. Create the tunnel and mint the token

1. Cloudflare dashboard → **Zero Trust** → **Networks** → **Tunnels** →
   **Create a tunnel**.
2. Name it e.g. `homelab-forge-public` (remotely managed).
3. Choose **Docker** as the connector environment.
4. **Copy only the tunnel token** (`eyJ...`) — not the full install command.
5. Leave the tab open; public hostnames can be added next.

### C. Store the token in Vault (never git)

On `localpower` (Vault unsealed; see [vault.md](./vault.md)):

```bash
kubectl -n forge-system port-forward svc/vault 8200:8200 &
export VAULT_ADDR=http://127.0.0.1:8200
export VAULT_TOKEN="$(cat /media/diestrin/data/secrets/vault/root.token)"

# Paste the token interactively; do not put it in shell history files or git.
vault kv put secret/forge/cloudflare tunnel_token='PASTE_TOKEN_HERE'

# Terraform provider token — create Custom Token FIRST with exactly:
#   Account → Cloudflare Tunnel → Edit  (account that owns the tunnel)
#   Zone    → DNS               → Edit  (specific zone: diegobarahona.com)
# See terraform/edge/README.md for the full permission table. Keep tunnel_token.
vault kv patch secret/forge/cloudflare api_token='PASTE_API_TOKEN_HERE'
```

Confirm ExternalSecret after Argo syncs Application `cloudflare-tunnel`:

```bash
kubectl -n cloudflare get externalsecret cloudflared-token
kubectl -n cloudflare get secret cloudflared-token
kubectl -n cloudflare rollout status deploy/cloudflared
kubectl -n cloudflare logs -l app.kubernetes.io/name=cloudflared --tail=50
```

Expect connectors **Healthy** in the Zero Trust tunnel UI.

### D. Public hostnames (origin = Traefik HTTP)

In the tunnel’s **Public Hostname** tab, add routes (canary first):

| Hostname | Service |
| --- | --- |
| `localpower.diegobarahona.com` | `http://traefik.kube-system.svc.cluster.local:80` |
| then media / requests / obico / gbrain / s3 | same service |

Prefer applying the same set via `terraform/edge` (import existing tunnel
`cff7eb98-4b08-439b-80ae-84315c4f1676` first). Keep the original **Host**
header (default). Do not point origins at individual ClusterIP app Services —
Traefik must remain the in-cluster router.

### E. DNS canary then migrate

1. **Canary:** change only `localpower.diegobarahona.com` to a **proxied**
   CNAME → `<tunnel-id>.cfargotunnel.com` (Zero Trust can create this when the
   zone is on Cloudflare).
2. Verify from **phone LTE** (not home LAN):
   `curl -sI https://localpower.diegobarahona.com` → HTTP 200; certificate is
   Cloudflare / correct hostname.
3. Leave router 80/443 forwards open (dual-path).
4. Migrate remaining public names the same way; verify Jellyfin playback,
   Chromecast, Seerr, Obico websockets, Garage, a PR preview host.
5. After canary + media smoke off-LAN, close router WAN ports and tighten UFW
   per [wan-port-close.md](./wan-port-close.md) (#120).

### F. Rollback

1. Point the hostname CNAME/A back to the previous No-IP / home path.
2. Scale connectors down if needed:
   `kubectl -n cloudflare scale deploy/cloudflared --replicas=0`
3. Traefik + temporary router dual-path: re-add 80/443 forwards and
   `OPEN_HTTP=1 ./k8s/bootstrap/ufw-k3s.sh` if needed (see
   [wan-port-close.md](./wan-port-close.md)).

## GitOps + Terraform layout

| Path | Role |
| --- | --- |
| `k8s/platform/cloudflare-tunnel/` | Namespace, ExternalSecret, NetworkPolicies, Deployment |
| `k8s/overlays/root/applications.yaml` | Application `cloudflare-tunnel` |
| `terraform/edge/` | Tunnel public hostnames + proxied DNS (ADR-019); import existing |

Pin `cloudflare/cloudflared:<tag>`; `--no-autoupdate`. Two replicas for connector
HA only.

## host-watch

`cloudflared` runs in-cluster (seen via `containerd`). Allowlist includes
`cloudflared` and Cloudflare peer orgs for any future host-side connector.
Never disable UFW for the tunnel (outbound only).

## Troubleshooting

### HTTP 502 with `dial tcp …:80: connect: connection refused`

Cloudflare edge returns 502 when `cloudflared` cannot open the origin. Confirm:

1. Public hostname service URL is
   `http://traefik.kube-system.svc.cluster.local:80`.
2. `kubectl -n cloudflare logs -l app.kubernetes.io/name=cloudflared` shows the
   dial error (not an Ingress/app 5xx).
3. NetworkPolicy `cloudflare/allow-egress-traefik` allows Traefik **targetPorts**
   `8000`/`8443` (and Service ports `80`/`443`). k3s evaluates egress after
   kube-proxy DNAT; allowing only `:80`/`:443` REJECTs the post-DNAT flow to
   Traefik’s container ports and surfaces as connection refused.

From a debug pod labeled like `cloudflared`, curl with
`Host: localpower.diegobarahona.com` to the Traefik Service should return 200
once the policy is correct.

## Related

- [network-exposure.md](./network-exposure.md) — WAN / dual-path posture
- [forge-site-preview.md](./forge-site-preview.md) — wildcard previews
- [media.md](./media.md) — family public URLs unchanged
- [vault.md](./vault.md) — Vault access / ESO
- [gitops.md](./gitops.md) — merge → Argo
