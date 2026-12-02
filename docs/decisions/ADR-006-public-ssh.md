# ADR-006: Hardened SSH (LAN + Tailscale; WAN retired)

## Status

Accepted (2026-08-06). **Amended 2026-12-01** — public WAN SSH retired (#120);
remote path is Tailscale (ADR-018); LAN remains the physical backdoor.

## Context

The MacBook Air reaches this NUC via Cursor over SSH. Phase 0 originally kept
**public SSH** (No-IP / router forward → host OpenSSH) as the remote-dev entry
path, with key-only auth, UFW rate-limits, and fail2ban.

As of the hybrid-access cutover (Cloudflare Tunnel for HTTPS + Tailscale for
mesh), inbound WAN SSH is unnecessary risk. ADR-018 already provides off-LAN
SSH. Closing router WAN forwards and world UFW `22` completes that model (#120).

## Decision

1. **SSH listeners:** host OpenSSH on `:22` remains the only SSH server
   (`tailscale up --ssh=false`). Key-only authentication; no passwords.
2. **Reachability after #120:**
   - **LAN:** allow / rate-limit `22/tcp` from `LAN_CIDR` only (default
     `192.168.86.0/24`).
   - **Remote:** Tailscale mesh → same OpenSSH (MagicDNS / `100.x`) — ADR-018.
   - **Public internet:** no router forward for SSH; UFW must not allow world
     `:22`.
3. `PermitRootLogin no`. Prefer `AllowUsers` locked to the operator account.
4. Firewall: never `ufw disable`. fail2ban (or equivalent) stays mandatory for
   LAN/Tailscale noise.
5. Break-glass: physical/LAN console access must remain available before
   tightening SSH. Apply live UFW changes with a second open session and a
   numbered-status backup (`security/scripts/ufw-close-wan-keep-lan-ssh.sh`).
6. Historical non-default external SSH ports on the Google router are removed
   with the WAN forward checklist
   ([`docs/runbooks/wan-port-close.md`](../runbooks/wan-port-close.md)).

## Consequences

- Phase 0 hardening remains non-negotiable before other exposure; the Phase 0
  script now seeds **LAN-only** SSH instead of world `limit 22/tcp`.
- Portfolio narrative: hardened SSH + Tailscale failover + closed WAN ports.
- Cursor / Claude / My Machines remote SSH targets Tailscale (or LAN), not the
  home WAN IP.
- Rollback: re-add a temporary world or router SSH forward only if Tailscale and
  LAN are both unavailable — prefer console; document in the private inventory.
