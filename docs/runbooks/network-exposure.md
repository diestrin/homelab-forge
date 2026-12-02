# Network exposure (Phase 0 → hybrid access)

Public, redacted runbook. Home IPs and router UI details live in the private
bootstrap inventory (outside git): `/media/diestrin/data/secrets/bootstrap/inventory.private.md`.

## Uplink

| Interface | Role |
| --- | --- |
| `wlp0s20f3` (Wi-Fi) | **Active default** uplink |
| `eno1` (ethernet) | Present but unused; optional future reliability hardening |

## Intended WAN path

**Primary public HTTPS (ADR-003 amended / #118):**

```text
Internet → Cloudflare edge (HTTPS) → Tunnel → cloudflared → Traefik Ingress
```

**After #120 (WAN ports closed):** router no longer forwards 80/443/SSH to the
NUC. Dual-path rollback steps:
[`wan-port-close.md`](./wan-port-close.md) (UFW + Google Home checklist).

- Preferred app hostname: `localpower.diegobarahona.com` (+ `*.localpower...`)
- Tunnel cutover: proxied CNAME → `<tunnel-id>.cfargotunnel.com` (zone on Cloudflare).
- Historical No-IP CNAME → home A record is demoted after DNS migrates.
- SSH: **LAN CIDR + Tailscale only** (ADR-006 amended / ADR-018). No WAN SSH.

## Hotspot failover (Tailscale SSH)

When the NUC uplink is a phone hotspot, the router/No-IP path usually cannot
accept inbound SSH or HTTPS (mobile CGNAT). Use Tailscale for **plain SSH**
failover (MagicDNS or Tailscale IP). Public HTTPS uses the **outbound**
Cloudflare Tunnel once DNS is cut over. Do not disable UFW.

- Decision: [ADR-018](../decisions/ADR-018-tailscale-ssh-failover.md)
- Runbook: [hotspot-wan-failover.md](./hotspot-wan-failover.md)
- Install: Nix system-manager (`nix/modules/system/tailscale.nix`) + HM CLI;
  wrappers `security/scripts/install-tailscale.sh`, `security/scripts/ufw-tailscale.sh`
- HTTPS tunnel: [cloudflare-tunnel.md](./cloudflare-tunnel.md)
- WAN close: [wan-port-close.md](./wan-port-close.md)

## Public ports

| Port | After #120 |
| --- | --- |
| SSH (`22` on host) | LAN CIDR + Tailscale (`tailscale0`) only |
| `80` / `443` | **Closed** on WAN/UFW world; Traefik still serves tunnel origin in-cluster |

Bootstrap default: `k8s/bootstrap/ufw-k3s.sh` uses `OPEN_HTTP=0`. Temporary
dual-path / HTTP-01 rollback: `OPEN_HTTP=1`. Live tighten:
`./security/scripts/ufw-close-wan-keep-lan-ssh.sh`.

## Controls

- SSH: key-only (`PasswordAuthentication no`), `PermitRootLogin no`, `AllowUsers`
  set — ADR-006 (amended).
- Firewall: UFW default-deny inbound; LAN-limited SSH; Tailscale via
  `ufw-tailscale.sh` (`tailscale0`, optional UDP `41641`) — never `ufw disable`.
- IDS: in-tree `security/host-watch/` user timer + ntfy (topic outside git).

## Operator checks

```bash
ss -tlnp | grep -E ':22|:80|:443'
sudo ufw status verbose
sudo fail2ban-client status sshd
dig +short localpower.diegobarahona.com
curl -fsSI https://localpower.diegobarahona.com | head -8
```
