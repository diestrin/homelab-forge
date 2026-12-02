# Operations — cold start & day-2 checks

Single-page operator runbook: what to do after a reboot (or power loss) and how to
verify the platform is healthy. Public and redacted — personal externals (router UI,
exact forward mappings, ntfy topic) live in the private bootstrap inventory outside
git (`/media/diestrin/data/secrets/bootstrap/inventory.private.md`).

## Cold-start sequence (after reboot)

Everything below assumes SSH access to the host as the operator user.

If `forge-vault-unseal.service` is enabled (`k8s/bootstrap/install-vault-unseal.sh`),
step 3's unseal + ESO restart happen at boot. Verify with the health matrix
anyway — the unit is a oneshot, not a watchdog.

### 1. Host basics

k3s, rootless Docker, fail2ban, and UFW start automatically. Verify:

```bash
sudo ufw status verbose                 # default-deny; LAN SSH; no world 80/443 after #120
sudo fail2ban-client status sshd
systemctl --user status host-watch.timer
kubectl get nodes                       # Ready
```

### 2. WAN path (Cloudflare Tunnel; WAN ports closed after #120)

DNS and tunnel connectors are external/cluster state; nothing to start on the
router for HTTPS after cutover — only verify:

```bash
dig +short localpower.diegobarahona.com
curl -fsSI https://localpower.diegobarahona.com | head -8
kubectl -n cloudflare get deploy,pods,externalsecret 2>/dev/null
```

- **Primary HTTPS:** Cloudflare Tunnel → Traefik — see
  [cloudflare-tunnel.md](./cloudflare-tunnel.md). Dig may show Cloudflare IPs /
  tunnel CNAMEs rather than the home WAN A record.
- **WAN ports:** router 22/80/443 forwards removed; UFW world allows removed —
  [wan-port-close.md](./wan-port-close.md). Rollback re-adds forwards +
  `OPEN_HTTP=1` UFW only if the tunnel is down.
- SSH: LAN + Tailscale ([hotspot-wan-failover.md](./hotspot-wan-failover.md)).
  Restart the My Machines worker after uplink changes if unhealthy
  (`systemctl --user restart cursor-my-machines-worker.service`).

### 3. Unseal Vault

Vault always starts **sealed** (Shamir 1-of-1, ADR-007). Until unsealed, ESO cannot
refresh secrets. See [vault.md](./vault.md).

With `forge-vault-unseal.service` enabled, this is automatic after k3s comes up.
Check:

```bash
systemctl status forge-vault-unseal.service
kubectl get clustersecretstore vault-backend   # Ready True
```

Manual fallback (unit missing, or it failed):

```bash
kubectl -n forge-system port-forward svc/vault 8200:8200 &
export VAULT_ADDR=http://127.0.0.1:8200
vault operator unseal "$(jq -r '.unseal_keys_b64[0]' /media/diestrin/data/secrets/vault/init.json)"
vault status                            # Sealed: false
```

Keep the port-forward running (or restart it later) if factory workers need
AppRole logins; the demo app serves fine with Vault sealed.

Confirm ESO re-validated the store (it caches "Vault is sealed" across unseal).
The boot unit restarts ESO after unseal. If you unsealed by hand and apps stay
Degraded:

```bash
kubectl get clustersecretstore vault-backend   # Ready True
# If still InvalidProviderConfig / "Vault is sealed", or ExternalSecrets
# SecretSyncedError with a Valid store:
kubectl -n default rollout restart deploy/external-secrets
```

### 4. Traefik / certificates

Public browsers use **Cloudflare edge TLS**. In-cluster Traefik still terminates
legacy LE certs where Ingress objects keep them; HTTP-01 renewal needs public
`:80` and will fail once WAN ports are closed — that is expected for CF-fronted
hosts (edge TLS + HTTP origin). See [cloudflare-tunnel.md](./cloudflare-tunnel.md).

```bash
kubectl get certificates -A             # may stay Ready until expiry; not required for CF edge
kubectl -n cloudflare get pods          # cloudflared Running
curl -fsSI https://localpower.diegobarahona.com | head -8
```

### 5. Argo CD

Argo reconnects to GitHub on its own; no action needed. Verify sync:

```bash
kubectl -n forge-system get applications.argoproj.io
```

All apps `Synced`/`Healthy`. Steady-state changes ship by merging to `main`
([gitops.md](./gitops.md)); never `kubectl apply` around Argo.

### 6. Factory (optional)

Only if agent work is queued ([factory.md](./factory.md)):

```bash
./forge factory list                    # review the proposed queue first
systemctl --user start forge-factory-worker
```

The worker needs the Vault port-forward from step 3 for AppRole + GitHub App tokens.

## Quick health matrix

| Check | Command | Expected |
| --- | --- | --- |
| Firewall | `sudo ufw status` | default-deny; 22 limit; 80,443 allow |
| Node | `kubectl get nodes` | `Ready` |
| Vault | `vault status` | `Sealed: false` |
| Certs | `kubectl get certificates -A` | `READY True` |
| GitOps | `kubectl -n forge-system get applications.argoproj.io` | `Synced/Healthy` |
| Public HTTPS | `curl -fsSI https://localpower.diegobarahona.com` | `HTTP/2 200` |
| Grafana (Tailscale) | `kubectl -n monitoring get ingress grafana-tailscale` then curl MagicDNS | `ADDRESS` set; HTTPS 200/302 on tailnet |
| Jellyfin | `curl -fsSI https://media.localpower.diegobarahona.com` | `HTTP/2 200` (after media MVP, ADR-014) |
| Jellyseerr | `curl -fsSI https://requests.localpower.diegobarahona.com` | `HTTP/2 200` or `307` |
| Monitoring | `kubectl -n monitoring get pods` | Prometheus/Grafana/Alertmanager/Loki/Alloy Running |
| Tailscale operator | `kubectl -n forge-system get application tailscale-operator` | Synced/Healthy after Vault OAuth (#119) |
| IDS | `systemctl --user status host-watch.timer` | active |

## Observability

Prometheus + Grafana + Loki (TASK-012 and follow-on log aggregation) run in namespace
`monitoring`, synced by Argo CD Applications `monitoring` (metrics Helm), `loki`,
`alloy`, and `monitoring-manifests` (rules, Tailscale Grafana Ingress, secrets,
Loki datasource). Grafana is mesh-only (#119). See
[k8s/platform/metrics/README.md](../../k8s/platform/metrics/README.md)
for Vault paths, dashboard tour, log Explore, and alert smoke-test procedure.

Vault paths used by ExternalSecrets:

| Path | Purpose |
| --- | --- |
| `secret/forge/ntfy` | ntfy topic URL (Alertmanager webhook) |
| `secret/forge/alerts/slack` | Slack Incoming Webhook for `#forge-alerts` |
| `secret/forge/grafana` | Grafana admin credentials |
| `secret/forge/media` | qBittorrent password + Servarr API keys (ADR-014) |
| `secret/forge/tailscale` | Operator OAuth client id/secret (#119) |

After reboot: unseal Vault (step 3) before expecting fresh ESO sync or Grafana login.
The former shell CronJob `forge-node-alert` is superseded by PrometheusRule alerts.

## Related runbooks

- [media.md](./media.md) — Jellyfin + arr stack first-run (ADR-014).
- [tailscale-admin-apps.md](./tailscale-admin-apps.md) — Arr + Grafana on Tailscale (#119).
- [network-exposure.md](./network-exposure.md) — WAN path, ports, SSH hardening.
- [hotspot-wan-failover.md](./hotspot-wan-failover.md) — phone hotspot + Tailscale SSH (ADR-018).
- [vault.md](./vault.md) — init, unseal, policies, ESO.
- [gitops.md](./gitops.md) — Argo CD flow from `main`.
- [factory.md](./factory.md) — task queue, worker daemon, review gate.
- [restore.md](./restore.md) — disaster recovery.
- [bootstrap-clean-host.md](./bootstrap-clean-host.md) — provisioning a fresh machine.
