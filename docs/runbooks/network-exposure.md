# Network exposure (Phase 0)

Public, redacted runbook. Home IPs and router UI details live in the private
bootstrap inventory (outside git): `/media/diestrin/data/secrets/bootstrap/inventory.private.md`.

## Uplink

| Interface | Role (Phase 0) |
| --- | --- |
| `wlp0s20f3` (Wi-Fi) | **Active default** uplink |
| `eno1` (ethernet) | Present but unused; optional future reliability hardening |

## Intended WAN path

**Primary public HTTPS (ADR-003 amended / #118):**

```text
Internet → Cloudflare edge (HTTPS) → Tunnel → cloudflared → Traefik Ingress
```

**Dual-path / rollback (until #120 closes router ports):**

```text
Internet → DDNS hostname → home router port-forward → NUC :80/:443 → Traefik
```

- Preferred app hostname: `localpower.diegobarahona.com` (+ `*.localpower...`)
- Tunnel cutover: proxied CNAME → `<tunnel-id>.cfargotunnel.com` (zone on Cloudflare).
- Historical No-IP CNAME → home A record remains valid until DNS migrates; keep
  router 80/443 during canary. Details: [cloudflare-tunnel.md](./cloudflare-tunnel.md).
- Historical note: router may forward a non-default external SSH port to NUC `:22`.
  Confirm in the router UI; do not publish the external port mapping in this file.
  WAN SSH retirement is #120 (LAN + Tailscale only).

## Hotspot failover (Tailscale SSH)

When the NUC uplink is a phone hotspot, the router/No-IP path usually cannot
accept inbound SSH or HTTPS (mobile CGNAT). Use Tailscale for **plain SSH**
failover (MagicDNS or Tailscale IP). Public HTTPS uses the **outbound**
Cloudflare Tunnel once DNS is cut over. Do not disable UFW.

- Decision: [ADR-018](../decisions/ADR-018-tailscale-ssh-failover.md)
- Runbook: [hotspot-wan-failover.md](./hotspot-wan-failover.md)
- Install: Nix system-manager (`nix/modules/system/tailscale.nix`) + HM CLI;
  wrappers `security/scripts/install-tailscale.sh`, `security/scripts/ufw-tailscale.sh`
- Admin UIs (Arr + Grafana): Tailscale Kubernetes Operator mesh Ingress (#119) —
  [tailscale-admin-apps.md](./tailscale-admin-apps.md). Not Funnel; not public DNS.
- HTTPS tunnel (family/demo hosts, #118): [cloudflare-tunnel.md](./cloudflare-tunnel.md)

## Public ports

| Port | Phase 0 / dual-path | After #120 |
| --- | --- | --- |
| SSH (`22` on host) | **Allowed** (UFW rate-limit + fail2ban) | LAN CIDR + Tailscale only |
| `80` / `443` | Open with Traefik (LE HTTP-01 + dual-path) | **Closed** on WAN; Traefik still serves tunnel origin in-cluster |

Open 80/443 only when Traefik is ready to serve ACME in the same session (`k8s/bootstrap/ufw-k3s.sh`).
Do not close router 80/443 until tunnel canary + media smoke tests pass off-LAN.

## Controls

- SSH: key-only (`PasswordAuthentication no`), `PermitRootLogin no`, `AllowUsers` set — ADR-006.
- Firewall: UFW default-deny inbound; `ufw limit 22/tcp`; Tailscale via
  `ufw-tailscale.sh` (`tailscale0`, optional UDP `41641`) — never `ufw disable`.
- IDS: in-tree `security/host-watch/` user timer + ntfy (topic outside git).

## Operator checks

```bash
ss -tlnp | grep -E ':22|:80|:443'
sudo ufw status verbose
sudo fail2ban-client status sshd
dig +short localpower.diegobarahona.com
```
