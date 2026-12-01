#!/usr/bin/env bash
# Privileged Phase 1 host bits via system-manager (requires sudo TTY).
#   ./nix/scripts/apply-system-privileged.sh
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
FLAKE="$REPO_ROOT/nix"

echo "==> Caching sudo credentials"
sudo -v

echo "==> system-manager switch (localpower)"
nix run 'github:numtide/system-manager' -- switch --flake "$FLAKE#localpower" --sudo

# system-manager --sudo / root nix ops can flip /nix/store to root:nixbld.
# Restore single-user ownership so later ./bootstrap / HM still works.
store_owner="$(stat -c '%U' /nix/store 2>/dev/null || true)"
if [[ "$store_owner" != "$(id -un)" ]]; then
  echo "==> Restoring single-user ownership of /nix/store (was ${store_owner:-unknown})"
  sudo chown "$(id -un):$(id -gn)" /nix/store
fi

echo "==> Verification"
test -f /etc/sysctl.d/99-homelab-forge.conf
test -f /etc/systemd/journald.conf.d/99-homelab-forge.conf
sysctl fs.inotify.max_user_watches fs.inotify.max_user_instances || true
systemctl is-active homelab-forge-sysctl.service || true
systemctl is-enabled tailscaled || true
systemctl is-active tailscaled || true
command -v tailscale || test -x /run/system-manager/sw/bin/tailscale

echo
echo "==> Privileged Phase 1 system-manager apply complete."
echo "    SSH/UFW/fail2ban remain under security/scripts/ (Phase 0)."
echo "    Tailscale daemon is Nix/system-manager (ADR-018); next:"
echo "      ${REPO_ROOT}/security/scripts/ufw-tailscale.sh"
echo "      sudo tailscale up --ssh=false"
