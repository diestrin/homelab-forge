# Security components

## host-watch

In-tree host IDS imported from the former sibling repo (ADR-005).

```bash
./security/scripts/install-host-watch.sh
```

Runtime config (ntfy URL, allowlists) lives under `~/.config/host-watch/` — not in git.
Bootstrap secrets: [`docs/runbooks/bootstrap-secrets.md`](../docs/runbooks/bootstrap-secrets.md).

## Phase 0 host hardening

Requires a real TTY + sudo (physical console break-glass available):

```bash
./security/scripts/apply-phase0-privileged.sh
```

This backs up sshd/UFW/fail2ban, applies key-only SSH (`99-homelab-forge.conf`),
enables UFW default-deny with **LAN-only** rate-limited SSH (80/443 stay closed;
ADR-006 / #120), starts fail2ban, and enables user linger for host-watch.

Live hosts that still have world `22`/`80`/`443`: run
`./security/scripts/ufw-close-wan-keep-lan-ssh.sh` (never `ufw disable`). Router
checklist: [`docs/runbooks/wan-port-close.md`](../docs/runbooks/wan-port-close.md).

## Tailscale SSH failover (ADR-018)

Secondary WAN path for plain SSH when the NUC is on a phone hotspot. Daemon and
CLI come from **Nix** (system-manager + Home Manager), not apt. Privileged apply
needs TTY + sudo; never commit auth keys.

```bash
./bootstrap                              # HM: Tailscale CLI
./security/scripts/install-tailscale.sh  # system-manager: tailscaled
./security/scripts/ufw-tailscale.sh
sudo tailscale up --ssh=false
```

Runbook: [`docs/runbooks/hotspot-wan-failover.md`](../docs/runbooks/hotspot-wan-failover.md).
Keep UFW enabled; update `~/.config/host-watch/allowlists.toml` from the in-tree
example when enabling Tailscale.
