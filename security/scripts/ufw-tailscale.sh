#!/usr/bin/env bash
# Reconcile UFW with Tailscale (ADR-018). Never disables UFW.
# Idempotent: duplicate allow rules are harmless.
set -euo pipefail

ALLOW_DIRECT_UDP="${ALLOW_DIRECT_UDP:-1}"

if [[ "${EUID}" -ne 0 ]]; then
  echo "Re-running with sudo..."
  exec sudo ALLOW_DIRECT_UDP="$ALLOW_DIRECT_UDP" bash "$0" "$@"
fi

command -v ufw >/dev/null 2>&1 || {
  echo "error: ufw not installed" >&2
  exit 1
}

echo "==> Allow all traffic on Tailscale interface (mesh SSH / peers)"
ufw allow in on tailscale0 comment 'tailscale mesh' || true
ufw allow out on tailscale0 comment 'tailscale mesh' || true

echo "==> Allow OpenSSH from Tailscale CGNAT (belt-and-suspenders after #120)"
# `tailscale ping` can succeed while TCP :22 is dropped if only iface rules exist
# and world SSH was removed. Explicit CGNAT source keeps MagicDNS SSH working.
ufw allow from 100.64.0.0/10 to any port 22 proto tcp comment 'SSH Tailscale CGNAT (homelab-forge)' || true

if [[ "$ALLOW_DIRECT_UDP" == "1" ]]; then
  echo "==> Allow Tailscale direct WireGuard UDP (improves path; DERP still works without it)"
  ufw allow 41641/udp comment 'tailscale direct' || true
else
  echo "==> ALLOW_DIRECT_UDP=0 — skipping UDP 41641"
fi

echo "==> Reloading UFW (UFW stays enabled)"
ufw reload
ufw status verbose

echo "OK: UFW reconciled for Tailscale. Do not run 'ufw disable'."
echo "    From a peer: ssh diestrin@\$(tailscale ip -4)   # or MagicDNS"
