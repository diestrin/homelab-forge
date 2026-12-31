# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- `bac-ledger-sync` (ADR-020): CronJobs that load BAC Credomatic email notices and
  PDF statements into the household ledger sheet. Ships paused and in dry run; see
  [`apps/bac-ledger-sync/README.md`](./apps/bac-ledger-sync/README.md).
- Cluster-internal Bazarr 1.6.3 (`media` namespace) so subtitles download beside
  the Radarr and Sonarr libraries (#102). Tailscale Ingress only. The namespace
  CPU limit quota goes from 12 to 14 so certificate renewals still have room.
- Family onboarding steps for Jellyfin and Seerr in
  [`docs/runbooks/media.md`](./docs/runbooks/media.md) (#103).

- External Secrets logs in to Vault with Kubernetes auth instead of an expiring
  static token (#90): `k8s/bootstrap/configure-vault-eso-auth.sh`, ServiceAccount
  `vault-eso-auth`, and alert A9 `ForgeSecretStoreNotReady`.

- Close WAN ports / keep LAN SSH (#120):
  [`security/scripts/ufw-close-wan-keep-lan-ssh.sh`](./security/scripts/ufw-close-wan-keep-lan-ssh.sh)
  (backup + delete world 80/443/22; LAN limit + `tailscale0`), ADR-006 amendment,
  and [`docs/runbooks/wan-port-close.md`](./docs/runbooks/wan-port-close.md)
  (Google Home port-forward checklist + UFW rollback). Router UI changes remain
  operator-led; never `ufw disable`.

- Terraform edge root (`terraform/edge/`, ADR-019): Cloudflare Tunnel +
  explicit public DNS hostnames and Tailscale ACL as code; Vault-backed
  provider env (`secret/forge/cloudflare` `api_token`, `secret/forge/tailscale`
  OAuth); import helpers for existing tunnel `cff7eb98-…`. Universal SSL /
  no multi-level `*.localpower` wildcard documented in runbooks.

- Cloudflare Tunnel for public HTTPS (#118): GitOps `cloudflared` in
  `k8s/platform/cloudflare-tunnel/` (Vault `secret/forge/cloudflare` →
  ExternalSecret), Traefik HTTP origin, ADR-003 / ADR-018 / `PLAN.md`
  amendments, host-watch allowlist, and
  [`docs/runbooks/cloudflare-tunnel.md`](./docs/runbooks/cloudflare-tunnel.md).
  DNS/token cutover is operator-led; WAN port close is #120.

- Tailscale-only Arr admin UIs + Grafana (#119): Kubernetes Operator GitOps
  (`k8s/platform/tailscale-operator/`, Vault `secret/forge/tailscale`),
  `ingressClassName: tailscale` for Radarr/Sonarr/Prowlarr/qBittorrent/Grafana,
  NetworkPolicies, ADR-014/018 amendments, and
  [`docs/runbooks/tailscale-admin-apps.md`](./docs/runbooks/tailscale-admin-apps.md).
  OAuth/ACL cutover is operator-led; Funnel stays off.

- Tailscale SSH failover for phone-hotspot WAN (ADR-018): Nix system-manager
  daemon + Home Manager CLI, UFW helper, host-watch allowlists, and
  [`docs/runbooks/hotspot-wan-failover.md`](./docs/runbooks/hotspot-wan-failover.md).

- Obico public endpoint (ADR-016): `https://obico.diegobarahona.com`
  with Let's Encrypt. `/admin` is denied at Traefik (Middleware `admin-deny`), and
  NetworkPolicies let Traefik reach the web pod and the ACME solver.

- Obico printer monitoring, cluster-internal (ADR-016): the upstream signed Helm
  chart through Argo CD, a database on `forge-postgres`, Vault-backed secrets,
  and CI that verifies and renders the pinned chart. No public route yet.

- S3-compatible object storage (ADR-015): single-node Garage with a public HTTPS
  endpoint and a LAN HTTPS endpoint on the same API.

- Media platform MVP (ADR-014): Jellyfin with Intel QSV and public HTTPS, plus an
  internal Prowlarr / Radarr / Sonarr / qBittorrent / Jellyseerr acquisition stack.
- Jellyseerr on `https://requests.diegobarahona.com`. Arr UIs stay
  ClusterIP (later: Tailscale mesh Ingress — #119).
- Cluster-internal FlareSolverr (`media` namespace) so Prowlarr can use it as
  an indexer proxy. No Ingress.

- Cluster log aggregation: Grafana Loki (7-day filesystem retention) and a Grafana Alloy
  DaemonSet, queried from Grafana Explore. Loki stays ClusterIP-only.

- Host systemd oneshot `forge-vault-unseal.service` that unseals Vault after k3s
  starts and restarts External Secrets so Argo apps recover without a manual ESO
  restart.

### Changed

- `k8s/bootstrap/ufw-k3s.sh` defaults to `OPEN_HTTP=0` so bootstrap does not
  re-open world 80/443 after Cloudflare Tunnel is standard. Phase 0
  `harden-ssh-ufw-fail2ban.sh` limits SSH to `LAN_CIDR` instead of world
  `limit 22/tcp` (#120).
- Public apps cut over to **single-label** hostnames for Universal SSL:
  `media` / `requests` / `obico` / `gbrain` / `s3` / `s3-lan`.diegobarahona.com
  (keep `localpower`). Terraform edge DNS+tunnel and Traefik Ingress/app URLs
  updated; legacy `*.localpower…` multi-label names dropped.
- Bump host Tailscale via Nix: overlay `tailscale` from `nixpkgs-unstable`
  (1.102.4 → 1.104.7) into Home Manager and system-manager so the CLI and
  `tailscaled` match. `nixpkgs-unstable` lock advanced; `nixos-25.05` / Home
  Manager pins unchanged (25.05 still ships Tailscale 1.82.5; host previously
  also saw system-manager's own pin at 1.98.8). Codex CLI follows unstable
  (0.154.0 → 0.172.0).
- qBittorrent image is 5.3.0. Radarr 7.0.3 already accepts the 5.2 login
  response, so the 5.2.3 pin is no longer required.
- Prowlarr image is 3.1.0. Probes still send `Host: localhost`, and the API
  key still comes from Vault.
- Request app is Seerr v3.5.2. The public URL is unchanged. The workload is
  `seerr`, and the existing `config/jellyseerr` directory is migrated on first
  boot. The Ingress object and TLS secret keep the name `jellyseerr`.
- Jellyfin image is 12.4 (`12.4ubu2604-ls60`). Linuxserver does not publish a
  bare `12.4` tag. 12.0 migrates the database; restore `config/jellyfin` to
  roll back.
- Alertmanager Slack `#forge-alerts` now posts when alerts resolve (ntfy already did).
- Disabled kube-prometheus-stack `KubeCPUQuotaOvercommit`; namespace CPU quotas are
  intentional burst ceilings on this single-node NUC.

### Fixed

- Tailscale `terraform/edge/acl.hujson`: restore `autogroup:member` →
  `autogroup:member` grant so MagicDNS / OpenSSH over the mesh works. The #119
  admin HTTPS-only grant left peer TUN traffic dropped (`reason="acl"`) while
  disco `tailscale ping` still succeeded.
- After closing world SSH (#120), allow OpenSSH from Tailscale CGNAT
  `100.64.0.0/10` in `ufw-close-wan-keep-lan-ssh.sh` and `ufw-tailscale.sh`
  (defense in depth alongside `allow in on tailscale0`).
- `ufw-close-wan-keep-lan-ssh.sh`: anchor world `80`/`443`/`22` deletes so
  `443/tcp` cannot match k3s API `6443/tcp`; document restore via
  `k8s/bootstrap/ufw-k3s.sh` (`OPEN_HTTP=0`) in
  [`docs/runbooks/wan-port-close.md`](./docs/runbooks/wan-port-close.md).
- Single-user Nix store permissions after privileged system-manager apply:
  [`docs/runbooks/nix-store-permissions.md`](./docs/runbooks/nix-store-permissions.md),
  early `./bootstrap` writability check, and post-switch `chown` in
  `nix/scripts/apply-system-privileged.sh` so HM is not left with
  `opening lock file … Permission denied`.
- Radarr can add qBittorrent 5.2. The 5.28 image treated qBittorrent's empty
  HTTP 204 login as a failure and reported "Unable to connect" on the host
  field. The image is now 7.0.3.
- Prowlarr CrashLoopBackOff: kubelet HTTP probes now send `Host: localhost` so
  Servarr ASP.NET host filtering accepts `/ping` (same on Radarr/Sonarr).
- Let’s Encrypt HTTP-01 for Garage: allow Traefik to reach cert-manager solver
  pods in `storage` (same pattern as media/obico/gbrain).

- Let’s Encrypt HTTP-01 for Jellyfin: allow Traefik (kube-system) to reach
  cert-manager solver pods in `media`. Without that NetworkPolicy, Traefik served
  its default self-signed cert.

## [0.1.0] - 2026-08-07

First tagged release: Phases 0–5 of [`PLAN.md`](./PLAN.md) complete on host
`localpower` (Ubuntu 24.04, Intel NUC).

### Added

- **Phase 0 — secure baseline:** hardened public SSH (keys only, fail2ban, UFW
  default-deny), in-tree `security/host-watch/` IDS with ntfy alerts, WAN
  inventory runbooks, host backups of sshd/UFW config.
- **Phase 1 — Nix foundation:** `nix/` flake with Home Manager
  (`diestrin@localpower`) and system-manager (sysctl/journald); idempotent
  `./bootstrap`.
- **Phase 2 — sandbox platform:** `./forge sandbox` CLI with layered isolation
  profiles (ADR-002): trusted L0, devcontainer L1, Incus L2, k8s-workload L3,
  agent-cell L4; rootless Docker, project-only mounts, smoke tests.
- **Phase 3 — k3s platform:** k3s + Traefik on 80/443 with Let's Encrypt
  (HTTP-01), Vault (ADR-007) + External Secrets Operator, Argo CD GitOps from
  `main` (ADR-008), namespaces/quotas/NetworkPolicies, node alert CronJob,
  public demo app at `localpower.diegobarahona.com`.
- **Phase 4 — agentic factory:** git task schema + YAML queue
  (`factory/tasks/`), GitHub Projects mirror (`forge factory sync`),
  orchestrator/worker playbooks, worker daemon in isolated worktree +
  agent-cell with budget watchdog, Vault AppRole + GitHub App token minting,
  human review gate before merge (ADR-004).
- **Phase 5 — portfolio hardening:** MIT `LICENSE`, CI on GitHub Actions
  (nix flake check, markdownlint, kustomize + kubeconform, factory schema
  validation, shellcheck) and full-history gitleaks scan, README with Mermaid
  architecture + threat model + "what this is not", operator cold-start
  runbook, clean Ubuntu 24.04 bootstrap test, asciinema demo of the factory
  flow, this changelog.

[Unreleased]: https://github.com/diestrin/homelab-forge/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/diestrin/homelab-forge/releases/tag/v0.1.0
