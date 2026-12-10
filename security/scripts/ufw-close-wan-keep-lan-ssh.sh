#!/usr/bin/env bash
# Close WAN 80/443 and world SSH on UFW; keep LAN SSH + Tailscale mesh (#120).
# Never disables UFW. Requires TTY + sudo. Idempotent where possible.
#
# Preconditions (verify before running):
#   - Public HTTPS via Cloudflare Tunnel returns 200 (cf-ray present)
#   - LAN SSH works:  ssh diestrin@<LAN-IP>
#   - Tailscale SSH works: ssh diestrin@<MagicDNS|100.x>
#   - Keep a second session / console open for break-glass
#
# Rollback: see docs/runbooks/wan-port-close.md § UFW rollback
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
LAN_CIDR="${LAN_CIDR:-192.168.86.0/24}"
BACKUP_DIR="${BACKUP_DIR:-$REPO_ROOT/backups}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
BACKUP_FILE="${BACKUP_DIR}/ufw-status-before-wan-close-${STAMP}.txt"

if [[ "${EUID}" -ne 0 ]]; then
  echo "Re-running with sudo..."
  exec sudo LAN_CIDR="$LAN_CIDR" BACKUP_DIR="$BACKUP_DIR" bash "$0" "$@"
fi

command -v ufw >/dev/null 2>&1 || {
  echo "error: ufw not installed" >&2
  exit 1
}

if ! ufw status 2>/dev/null | grep -qi 'Status: active'; then
  echo "error: UFW is not active — refusing to change rules (never run ufw disable)" >&2
  exit 1
fi

mkdir -p "$BACKUP_DIR"
echo "==> Backing up numbered UFW status to ${BACKUP_FILE}"
{
  echo "# captured ${STAMP} UTC"
  echo "# LAN_CIDR=${LAN_CIDR}"
  ufw status numbered
  echo
  ufw status verbose
} >"$BACKUP_FILE"
chmod 600 "$BACKUP_FILE"

delete_matching_rules() {
  # Delete all numbered rules whose status line matches the regex ($1).
  # Re-list after each delete because numbers shift.
  local pattern="$1"
  local max_passes=40
  local pass
  for ((pass = 1; pass <= max_passes; pass++)); do
    local line num
    line="$(ufw status numbered | sed -n 's/^\[\s*\([0-9][0-9]*\)\]\s\(.*\)$/\1|\2/p' | grep -E "$pattern" | head -1 || true)"
    [[ -z "$line" ]] && return 0
    num="${line%%|*}"
    echo "    deleting rule [${num}]: ${line#*|}"
    ufw --force delete "$num"
  done
  echo "error: still matched '${pattern}' after ${max_passes} deletes" >&2
  return 1
}

echo "==> Removing world allows for HTTP/HTTPS (80/443)"
# Anchor at start of the rule text so "443/tcp" does not match "6443/tcp" (k3s API).
# Require world sources only — keep any future LAN-scoped 80/443 rules intact.
delete_matching_rules '^(80)/(tcp|TCP).*(ALLOW|LIMIT).*(Anywhere|0\.0\.0\.0/0|::/0)'
delete_matching_rules '^(443)/(tcp|TCP).*(ALLOW|LIMIT).*(Anywhere|0\.0\.0\.0/0|::/0)'

echo "==> Removing world SSH allows / limits (keep LAN + Tailscale iface)"
# World SSH typically looks like "22/tcp ... Anywhere" without a from-CIDR.
# Do not delete rules that already mention the LAN CIDR or "tailscale".
delete_matching_rules '^(22)/(tcp|TCP).*(ALLOW|LIMIT).*(Anywhere|0\.0\.0\.0/0|::/0)'

echo "==> Ensuring LAN SSH (rate-limited) from ${LAN_CIDR}"
ufw limit from "${LAN_CIDR}" to any port 22 proto tcp comment 'SSH LAN only (homelab-forge #120)' || true

echo "==> Ensuring Tailscale SSH from CGNAT (100.64.0.0/10) + iface rules (ADR-018)"
# Interface allow alone is not enough after removing world SSH: clients can
# `tailscale ping` (disco) while TCP to 100.x:22 is dropped by UFW. Explicit
# source CIDR matches decrypted mesh traffic to OpenSSH.
ufw allow from 100.64.0.0/10 to any port 22 proto tcp comment 'SSH Tailscale CGNAT (homelab-forge #120)' || true
ufw allow in on tailscale0 comment 'tailscale mesh' || true
ufw allow out on tailscale0 comment 'tailscale mesh' || true

echo "==> Reloading UFW (stays enabled)"
ufw reload
echo
ufw status numbered
echo
ufw status verbose

echo
echo "OK: WAN 80/443 and world SSH removed from UFW."
echo "    Backup: ${BACKUP_FILE}"
echo "    Verify now (second terminal):"
echo "      ssh diestrin@\$(hostname -I | awk '{print \$1}') 'echo LAN_OK'"
echo "      ssh diestrin@\$(tailscale ip -4) 'echo TS_OK'"
echo "      # From a *peer* (not this host): ssh diestrin@\$(tailscale ip -4)"
echo "      curl -fsSI https://localpower.diegobarahona.com | head -5"
echo "    Next (human): remove Google router port-forwards — docs/runbooks/wan-port-close.md"
echo "    NEVER run: ufw disable"
