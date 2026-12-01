# Package ownership (apt vs Nix)

Phase 1 is **additive Nix**. Do not aggressively remove apt packages.

| Tool | Owner | Notes |
| --- | --- | --- |
| Kernel / firmware | apt / fwupd | ADR-001 — not Nix |
| OpenSSH, UFW, fail2ban | apt + Phase 0 scripts | Not system-manager |
| Tailscale | Nix: system-manager daemon + HM CLI | ADR-018; `nix/modules/system/tailscale.nix`; UFW via `ufw-tailscale.sh`; not apt |
| `zsh` binary | apt | HM configures via Nix oh-my-zsh / plugins |
| `git`, `jq`, `fzf`, `direnv` | apt **and** Nix HM | Nix profile usually wins on PATH; OK if versions differ |
| `rg`, `fd`, `bat`, `gh`, `age`, `tree`, `gnumake` | Nix (Home Manager) | Prefer HM over `nix-env -i` |
| `forge` | Nix HM wrapper → repo `./forge` | Phase 2 sandbox CLI |
| Rootless Docker | apt (Docker CE) | L1/L4 runtime; never mount socket into agent-cells |
| `nix` | single-user installer (`nix-env`) | Keep; do not replace casually. `/nix/store` must stay user-owned — see [nix-store-permissions.md](./nix-store-permissions.md) |
| Language runtimes (Node via nvm, etc.) | unmanaged / project flakes | Not global HM packages |
| Project toolchains | per-repo flake + direnv | See `sandbox/templates/flake-direnv/` |
| L1/L4 image packages | `sandbox/images/Dockerfile` | Nix + direnv inside container |
| `k3s` | official install script (`k8s/bootstrap/install-k3s.sh`) | Not Nix; data under `/media/diestrin/data/forge/k3s` |
| `kubectl`, `helm`, `vault` CLI | Nix (Home Manager) | Vault CLI is BSL — flake `allowUnfreePredicate` |
| Traefik / metrics-server / local-path | embedded in k3s | — |
| cert-manager / ESO / Argo CD / Vault server | cluster manifests + bootstrap scripts | Argo owns steady-state under `k8s/` |

## Conflicts

If `home-manager switch` fails with “conflict for the following files”, remove the imperative package:

```bash
nix-env -q
nix-env -e <pkg>
```

Then re-run `./bootstrap`.
