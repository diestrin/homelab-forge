# Tailscale-only admin apps (Arr + Grafana)

Expose Radarr, Sonarr, Prowlarr, qBittorrent, Bazarr, and Grafana on the Tailscale
tailnet only — never on Cloudflare public hostnames or Traefik WAN Ingress.
Parent epic: GitHub #117. This workstream: #119. Plan: Project store
`docs/hybrid-access-plan.md`. Related: [ADR-018](../decisions/ADR-018-tailscale-ssh-failover.md),
[ADR-014](../decisions/ADR-014-media-platform.md), [media.md](./media.md).

**Approach:** Tailscale **Kubernetes Operator** + `ingressClassName: tailscale`
(L7 HTTPS MagicDNS). Prefer this over host `tailscale serve` or public DNS +
IP allowlist. Funnel stays **off** (`PLAN.md` / ADR-018).

## URLs (after operator is healthy)

| App | MagicDNS pattern |
| --- | --- |
| Radarr | `https://radarr.<tailnet>.ts.net` |
| Sonarr | `https://sonarr.<tailnet>.ts.net` |
| Prowlarr | `https://prowlarr.<tailnet>.ts.net` |
| qBittorrent | `https://qbittorrent.<tailnet>.ts.net` |
| Bazarr | `https://bazarr.<tailnet>.ts.net` |
| Grafana | `https://grafana.<tailnet>.ts.net` |

Resolve the real `<tailnet>` from `tailscale status` / Ingress `ADDRESS`:

```bash
kubectl -n media get ingress -l forge.homelab/access=tailscale
kubectl -n monitoring get ingress grafana-tailscale
```

A new app needs three things: an Ingress, its port in the app namespace's policy
(`allow-arr-from-tailscale` for media), and the same port in
`allow-egress-to-admin-backends`
([`networkpolicy.yaml`](../../k8s/platform/tailscale-operator/networkpolicy.yaml)).
Without the last one the address answers **502**.

FlareSolverr stays ClusterIP (Prowlarr only). Jellyfin / Seerr stay on the
public path (#118). Do not add Arr or Grafana to Cloudflare Tunnel hostnames.

## Operator one-time setup (human — Tailscale admin console + Vault)

**Status (2026-12-01):** GitOps manifests merged (#122) but live mesh HTTPS is
**blocked** until the steps below exist in the Tailscale admin console + Vault.
Closing WAN ports (#120) may proceed once Cloudflare public HTTPS is healthy;
Arr/Grafana stay on port-forward until this section is done. No secrets in git.

GitOps will not become Healthy until these exist:

### 1. ACL tags and grants

Desired tags/grants live in [`terraform/edge/acl.hujson`](../../terraform/edge/acl.hujson)
([ADR-019](../decisions/ADR-019-terraform-edge.md)). Import the live policy
before apply (`terraform import tailscale_acl.tailnet acl`) — the resource
**replaces the whole policy file**. Until Terraform owns it, merge the same
block in [Tailscale Access controls](https://login.tailscale.com/admin/acls)
(do not wipe unrelated rules):

```json
{
  "tagOwners": {
    "tag:k8s-operator": ["autogroup:admin"],
    "tag:k8s": ["tag:k8s-operator"],
    "tag:homelab-admin": ["tag:k8s-operator"]
  },
  "grants": [
    {
      "src": ["autogroup:member"],
      "dst": ["autogroup:member"],
      "ip": ["*"]
    },
    {
      "src": ["autogroup:admin"],
      "dst": ["tag:homelab-admin", "tag:k8s"],
      "ip": ["tcp:443", "tcp:80"]
    }
  ]
}
```

Keep the **member → member** grant (or equivalent `*` allow). Without it,
OpenSSH over MagicDNS hangs while `tailscale ping` still works — host metrics
show `tailscaled_inbound_dropped_packets_total{reason="acl"}`. The k8s HTTPS
grant alone is not enough for user-device mesh SSH.

Tighten `src` later to specific devices or a `tag:family-ops` if needed.
Do **not** add Funnel `nodeAttrs` for `tag:k8s` / `tag:homelab-admin`.

Terraform ACL import/apply needs Trust credential **Policy file → Write**
(`policy_file`) plus companions `devices:core:read` and
`devices:posture_attributes` (see [`terraform/edge/README.md`](../../terraform/edge/README.md)).
The k8s operator scopes (`devices:core`, `auth_keys`, `services`) alone cannot
import/apply ACLs — prefer a separate TF OAuth client in Vault.

### 2. OAuth client

1. [Trust credentials](https://login.tailscale.com/admin/settings/trust-credentials) → create OAuth client.
2. Scopes: Devices Core **write**, Auth Keys **write**, Services **write**.
3. Tag: `tag:k8s-operator`.
4. Copy client ID + secret into Vault (never commit):

```bash
kubectl -n forge-system port-forward svc/vault 8200:8200
export VAULT_ADDR=http://127.0.0.1:8200
export VAULT_TOKEN="$(cat /media/diestrin/data/secrets/vault/root.token)"
vault kv put secret/forge/tailscale \
  oauth_client_id='…' \
  oauth_client_secret='…'
```

### 3. Enable HTTPS for the tailnet

Tailscale HTTPS certificates must be enabled for MagicDNS Ingress TLS
(Tailscale admin → DNS → HTTPS Certificates).

### 4. After Argo sync

```bash
kubectl -n forge-system get application tailscale-operator-manifests tailscale-operator
kubectl -n tailscale get pods,externalsecret,secret operator-oauth
kubectl -n media get ingress -l forge.homelab/access=tailscale
kubectl -n monitoring get ingress grafana-tailscale
```

Update Slack/Alertmanager Grafana links in
`k8s/platform/metrics/helm/kube-prometheus-stack-values.yaml`
(`grafanaAlertingUrl`) to the real `https://grafana.<tailnet>.ts.net/alerting/list`
via a small follow-up PR once `ADDRESS` is known.

## Smoke tests

From a **tailnet** device (MacBook with Tailscale up):

```bash
curl -fsSI "https://radarr.<tailnet>.ts.net" | head -5
curl -fsSI "https://grafana.<tailnet>.ts.net/login" | head -5
```

From **plain internet** (phone LTE, Tailscale off): the same hostnames must
fail (NXDOMAIN or timeout) — they are not on public DNS.

Rollback: remove Tailscale Ingress objects / scale operator to 0; Arr stay
ClusterIP (port-forward still works). Restore Grafana Traefik Ingress only if
you intentionally revert #119.

## Servarr auth note

Arr apps may restrict remote access until Authentication is Forms (or similar)
in each UI. First login may still use port-forward if auth blocks the proxy
Host header — then enable Forms auth and retest MagicDNS HTTPS.

Sonarr also enforces ASP.NET **Allowed Hosts**. A value like `127.0.0.1`
makes MagicDNS return **400 Invalid Hostname** even when the Ingress and pod
are healthy. GitOps sets `SONARR__SERVER__ALLOWEDHOSTS=*`; keep Forms auth
enabled so the tailnet remains the access boundary.

## host-watch

Operator/proxy traffic runs in-cluster (`tailscale` namespace). Host
`tailscaled` allowlists from ADR-018 remain sufficient unless a new **host**
listener appears. Do not disable UFW.
