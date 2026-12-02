#!/usr/bin/env bash
# Phase 3: reconcile UFW with k3s (flannel / CNI).
# Default: do NOT open world 80/443 (Cloudflare Tunnel is primary HTTPS — #118/#120).
# Never disables UFW.
set -euo pipefail

# OPEN_HTTP=1 only for dual-path / LE HTTP-01 rollback. Prefer tunnel + OPEN_HTTP=0.
OPEN_HTTP="${OPEN_HTTP:-0}"
LAN_CIDR="${LAN_CIDR:-192.168.86.0/24}"

if [[ "${EUID}" -ne 0 ]]; then
  echo "Re-running with sudo..."
  exec sudo OPEN_HTTP="$OPEN_HTTP" LAN_CIDR="$LAN_CIDR" bash "$0" "$@"
fi

command -v ufw >/dev/null 2>&1 || {
  echo "error: ufw not installed" >&2
  exit 1
}

echo "==> Allow CNI / flannel interfaces through UFW"
# Idempotent: ufw allow duplicates are ignored / renumbered harmlessly.
ufw allow in on cni0 comment 'k3s cni0' || true
ufw allow out on cni0 comment 'k3s cni0' || true
ufw allow in on flannel.1 comment 'k3s flannel' || true
ufw allow out on flannel.1 comment 'k3s flannel' || true

echo "==> Allow pod/service CIDR forwarding"
ufw route allow from 10.42.0.0/16 to any comment 'k3s pods' || true
ufw route allow from 10.43.0.0/16 to any comment 'k3s services' || true

echo "==> Allow API from localhost + LAN (not WAN)"
ufw allow from 127.0.0.1 to any port 6443 proto tcp comment 'k3s API localhost' || true
ufw allow from "${LAN_CIDR}" to any port 6443 proto tcp comment 'k3s API LAN' || true

if [[ "$OPEN_HTTP" == "1" ]]; then
  echo "==> OPEN_HTTP=1 — opening host 80/443 for Traefik dual-path / HTTP-01 rollback"
  ufw allow 80/tcp comment 'homelab-forge Ingress HTTP'
  ufw allow 443/tcp comment 'homelab-forge Ingress HTTPS'
else
  echo "==> OPEN_HTTP=0 (default) — leaving world 80/443 closed (Cloudflare Tunnel origin)"
fi

echo "==> Reloading UFW"
ufw reload
ufw status verbose

if [[ "$OPEN_HTTP" == "1" ]]; then
  echo "OK: UFW reconciled with k3s. Dual-path: confirm router forwards 80/443 before LE issuance."
else
  echo "OK: UFW reconciled with k3s without world 80/443. Public HTTPS: Cloudflare Tunnel (#118)."
  echo "    To re-open dual-path temporarily: OPEN_HTTP=1 $0"
  echo "    Live cutover of existing rules: ./security/scripts/ufw-close-wan-keep-lan-ssh.sh"
fi
