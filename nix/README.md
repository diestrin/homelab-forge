# Nix foundation (`localpower`)

Declarative user + selected host config for Ubuntu (ADR-001).

## Layout

| Path | Role |
| --- | --- |
| `flake.nix` / `flake.lock` | Pinned inputs (`nixpkgs` 25.05, Home Manager, system-manager) |
| `home/diestrin.nix` | Home Manager entry for user `diestrin` |
| `modules/home/*` | Shell (zsh/OMZ/Spaceship), git, direnv, CLIs |
| `hosts/localpower/` | system-manager entry (sysctl + journald + Tailscale) |
| `modules/system/*` | Root-owned drop-ins under `/etc` + `tailscaled` (ADR-018) |
| `scripts/apply-system-privileged.sh` | `sudo` apply for system-manager |

SSH / UFW / fail2ban stay under [`../security/scripts/`](../security/scripts/) (Phase 0).
Phase 3 CLIs via HM: `kubectl`, `helm`, `vault`, `claude-code` (pinned from Anthropic's official release manifest because nixpkgs can lag), `codex` (OpenAI Codex CLI, overlaid from `nixpkgs-unstable`), `tailscale` (overlaid from `nixpkgs-unstable` so HM CLI and system-manager `tailscaled` stay on a current release — 25.05 is stuck on 1.82.x).
k3s itself is installed by [`../k8s/bootstrap/install-k3s.sh`](../k8s/bootstrap/install-k3s.sh), not Nix.

## Apply (agents / humans)

From repo root:

```bash
./bootstrap                 # Home Manager only (no sudo)
./bootstrap --system        # + system-manager (interactive sudo)
```

Or step by step:

```bash
# User tooling
nix run home-manager/release-25.05 -- switch --flake ./nix#diestrin -b backup-phase1

# Host knobs (TTY + sudo)
./nix/scripts/apply-system-privileged.sh
```

## Checks

```bash
nix flake check ./nix
```

Builds the Home Manager activation package and the system-manager toplevel (no host mutation).

## Notes

- **Single-user Nix store ownership** — `/nix/store` must stay writable by the
  login user. If `./bootstrap` fails with `opening lock file … Permission denied`,
  see [`../docs/runbooks/nix-store-permissions.md`](../docs/runbooks/nix-store-permissions.md).
  `scripts/apply-system-privileged.sh` restores ownership after `system-manager --sudo`.
- **Flakes must be git-tracked** — Nix ignores untracked files in a dirty worktree.
- First HM switch may move conflicting dotfiles to `*.backup-phase1`. Pre-switch copies also live under gitignored `backups/phase1_*`.
- Imperative `nix-env -i` packages (e.g. older `gh` / `age`) conflict with HM; remove them before switch (`nix-env -e <pkg>`). Keep the installer `nix` package.
- `system-manager` uses its own nixpkgs pin (not `follows` 25.05) for evaluation compatibility.
- Tailscale is overlaid from `nixpkgs-unstable` into both Home Manager and system-manager (`flake.nix` `forgeOverlay`) so the CLI and `tailscaled` share one version. After bumping the lock, apply with `./bootstrap` then `./bootstrap --system` (or `./nix/scripts/apply-system-privileged.sh`) and restart the daemon if the unit path changed: `sudo systemctl restart tailscaled`.
- Project environments: copy [`../sandbox/templates/flake-direnv/`](../sandbox/templates/flake-direnv/) and `direnv allow`.
- Sandboxes (Phase 2): [`../forge`](../forge) / [`../sandbox/README.md`](../sandbox/README.md).
