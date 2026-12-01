#!/usr/bin/env bash
# Install Tailscale on localpower via Nix system-manager (ADR-018).
# Requires a real TTY + sudo. Does not run `tailscale up` (interactive auth).
# Never print or commit auth keys.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

echo "==> Applying system-manager config (includes tailscaled)"
"$REPO_ROOT/nix/scripts/apply-system-privileged.sh"

echo "==> Verifying Tailscale from Nix"
command -v tailscale || command -v /run/system-manager/sw/bin/tailscale
systemctl is-enabled tailscaled || true
systemctl is-active tailscaled || true
tailscale version || /run/system-manager/sw/bin/tailscale version || true

echo
echo "OK: Tailscale installed via Nix (system-manager)."
echo "Next:"
echo "  ${REPO_ROOT}/security/scripts/ufw-tailscale.sh"
echo "  sudo tailscale up --ssh=false"
echo "  # Prefer MagicDNS; record: tailscale status && tailscale ip -4"
echo "  # Runbook: docs/runbooks/hotspot-wan-failover.md"
echo
echo "Do not pass --auth-key on shared terminals or commit keys to git."
