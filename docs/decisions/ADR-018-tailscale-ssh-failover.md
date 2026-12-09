# ADR-018: Tailscale for SSH WAN failover

- Status: Accepted
- Date: 2026-12-01
- Related: ADR-005 (host-watch), ADR-006 (public SSH), ADR-012 (Cursor My Machines)

## Context

Home ISP uptime is unreliable. When the NUC uplink moves to a phone hotspot,
the existing WAN path (No-IP → home router port-forward → NUC) generally fails:
mobile CGNAT does not accept inbound port forwards for public SSH or HTTPS.

Cursor Remote SSH, Claude Code, and plain `ssh` need **first-class SSH**
(`user@host` with normal OpenSSH semantics). Cloudflare Tunnel SSH via
`cloudflared` ProxyCommand is a poor fit for those clients.

`PLAN.md` / ADR-003 originally rejected Cloudflare Tunnel as primary WAN;
**ADR-003 (amended 2026-12-01)** adopts Cloudflare Tunnel for **public HTTPS**
only (#118). This ADR remains the durable path for **SSH** failover. Tailscale
**Funnel** stays rejected as public WAN.

## Decision

1. **SSH failover path: Tailscale mesh VPN** on `localpower` and on operator
   clients that need remote SSH.
2. Prefer **MagicDNS** (`localpower` or `localpower.<tailnet>.ts.net`) or the
   stable Tailscale IP (`100.x`) as the SSH target for Cursor / Claude /
   OpenSSH. Keep using host OpenSSH (ADR-006); do not require Tailscale SSH
   as a separate product feature.
3. **Install with Nix**, not apt: `tailscaled` via system-manager
   (`nix/modules/system/tailscale.nix`); CLI also via Home Manager
   (`nix/modules/home/cli.nix`). Apply with `./nix/scripts/apply-system-privileged.sh`
   or `./security/scripts/install-tailscale.sh`.
4. **Do not disable UFW.** Reconcile firewall with
   `security/scripts/ufw-tailscale.sh` (allow `tailscale0`, optional UDP
   `41641` for direct peers). Update host-watch allowlists for `tailscaled`
   and the Tailscale CGNAT range (`100.64.0.0/10`).
5. **Cloudflare Tunnel** (ADR-003 amendment / #118) covers **public HTTPS**
   hostnames only — not agent SSH. During hotspot failover, HTTPS can stay up
   via the outbound tunnel while SSH uses Tailscale.
6. **Secrets:** interactive `tailscale up` login (or a short-lived auth key
   stored outside git / in Vault by the operator). Never commit auth keys or
   API tokens.

## Amendment (2026-12-01) — mesh admin HTTP(S)

SSH failover above is unchanged. **Additionally**, Arr admin UIs and Grafana
are exposed on the tailnet via the **Tailscale Kubernetes Operator**
(`ingressClassName: tailscale`, GitHub #119) — not host Funnel, not Cloudflare
public hostnames. Operator OAuth lives in Vault `secret/forge/tailscale`.
ACLs use `tag:k8s-operator` / `tag:k8s` / `tag:homelab-admin`. Runbook:
[`docs/runbooks/tailscale-admin-apps.md`](../runbooks/tailscale-admin-apps.md).

## Operational model

| Mode | Uplink | SSH path | Public HTTPS |
| --- | --- | --- | --- |
| Normal | Home ISP → router | **LAN + Tailscale** (WAN SSH closed — #120 / ADR-006 amended) | Cloudflare Tunnel → Traefik (WAN 80/443 closed after #120) |
| Failover | Phone hotspot | **Tailscale only** (expected) | Cloudflare Tunnel (outbound) when DNS/token healthy |
| Restored | Home ISP again | LAN + Tailscale; keep Tailscale as out-of-band | Tunnel remains primary HTTPS |

Runbook: [`docs/runbooks/hotspot-wan-failover.md`](../runbooks/hotspot-wan-failover.md).

## Consequences

- Operator clients must install Tailscale and join the same tailnet.
- Public demo URLs stay reachable during hotspot failover once Cloudflare
  Tunnel DNS is cut over (#118); SSH still requires Tailscale.
- Install and UFW changes need a TTY + sudo (same pattern as Phase 0 scripts).
- host-watch allowlists must stay in sync when Tailscale is enabled.
