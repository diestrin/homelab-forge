# homelab-forge — Master Plan

This document is the handoff for follow-up agents. **Do not implement host changes until the human asks to execute a specific phase.**

**Repo posture:** public from day one — treat every commit as world-readable (no secrets, no private ntfy topics, no real tokens).

## Vision

Turn Intel NUC host `localpower` (Ubuntu 24.04, 12 threads, 62 GiB RAM) into a
**portfolio-grade home software forge**:

1. **Remote engineering workstation** — public hardened SSH + Cursor using NUC CPU/RAM/disk.
2. **Declarative host** — Nix-first automation on Ubuntu for tooling and selected system config.
3. **Sandboxed multi-project runtime** — open/run projects without cross-contamination.
4. **Local Kubernetes** — k3s with Traefik Ingress; public HTTPS via Cloudflare Tunnel to Traefik (ADR-003 amended); dual-path No-IP/router until WAN close.
5. **Agent-driven development** — Cursor My Machines worker; GitHub Issues for tasks; PR review before deploy.
6. **Secrets** — HashiCorp Vault as system of record (after cluster exists).
7. **GitOps CD** — Argo CD syncs cluster state from `main` after merge.
8. **In-tree host IDS** — `host-watch` imported under `security/host-watch/`.

Success looks like a credible open-source repo demonstrating infrastructure judgment,
not a pile of manual `apt install` notes.

## Non-goals (v1)

- Multi-node HA cluster or multi-tenant SaaS.
- Fully autonomous production deploys without human review (PR review still required; Argo CD deploys what `main` already contains).
- Big-bang NixOS reinstall (Ubuntu + Nix for this roadmap).
- Rewriting `host-watch` during import (port as-is, then evolve).
- Tailscale Funnel as the primary WAN path (Cloudflare Tunnel is the chosen public HTTPS path — ADR-003 amended / #118).
- Long-term dual maintenance of sibling `../host-watch` after import.

## Current reality (summary)

See [`docs/current-state.md`](./docs/current-state.md).

Highlights:

- Nix + Home Manager present (Phase 1 flake under `nix/`); NixOS not in use.
- Phases 0–5 applied (see [`docs/current-state.md`](./docs/current-state.md)); `v0.1.0` tagged.
- Wi-Fi is the active uplink; ethernet is down.
- Data disk has ample space; root disk is smaller — put heavy state on `/media/diestrin/data`.
- WAN HTTPS: Cloudflare Tunnel → Traefik (cutover #118); dual-path No-IP/router until #120.
- SSH: LAN + Tailscale (ADR-018); public WAN SSH retired with #120.

## Architecture (target)

```text
                         Internet
                             |
                   Cloudflare edge (HTTPS)
                             |
                      Cloudflare Tunnel
                             |
          +------------------+-------------------+
          |         Ubuntu host (Nix+HM)         |
          |  SSH LAN+Tailscale | UFW | host-watch |
          +----------+--------------+------------+
                     |              |
            sandboxes (L1/L2)    k3s (containerd)
             agent cells           Traefik Ingress
                     |              | edge TLS (+ LE dual-path)
                     |         forge-system:
                     |           Vault + Argo CD
         PR review → merge main ──┘ syncs k8s/
```

### Control vs data plane

| Concern | Tooling |
| --- | --- |
| Host & user config | Nix flakes + Home Manager (+ system-manager or equivalent) |
| Project toolchains | Per-repo flakes + direnv |
| Isolation | Layered profiles (ADR-002) |
| Serving | k3s + Traefik Ingress + NetworkPolicies; CF edge TLS (+ LE dual-path) |
| WAN HTTPS | Cloudflare Tunnel → Traefik (primary); No-IP/router dual-path until #120 |
| Secrets | HashiCorp Vault (ADR-007); bootstrap sealed store until then |
| CD / GitOps | Argo CD tracks `main` → syncs `k8s/` (ADR-008) |
| Detection | In-tree `security/host-watch` + cluster/node alerts → ntfy |
| Factory | Git tasks + GitHub Projects board + orchestrator/worker agents (ADR-004) |

## Decision records

| ADR | Topic | Status |
| --- | --- | --- |
| [ADR-001](./docs/decisions/ADR-001-nix-on-ubuntu.md) | Nix on Ubuntu; defer NixOS | Accepted |
| [ADR-002](./docs/decisions/ADR-002-sandbox-model.md) | Layered sandbox profiles | Accepted |
| [ADR-003](./docs/decisions/ADR-003-k3s-ingress.md) | k3s + Traefik; CF Tunnel public HTTPS (amended) | Accepted |
| [ADR-004](./docs/decisions/ADR-004-agentic-factory.md) | Git tasks + GitHub Projects | Accepted |
| [ADR-005](./docs/decisions/ADR-005-host-watch-adoption.md) | Import host-watch in-tree | Accepted |
| [ADR-006](./docs/decisions/ADR-006-public-ssh.md) | Hardened SSH (LAN + Tailscale; WAN retired #120) | Accepted |
| [ADR-007](./docs/decisions/ADR-007-secrets-vault.md) | HashiCorp Vault | Accepted |
| [ADR-008](./docs/decisions/ADR-008-gitops-argocd.md) | Argo CD GitOps on `main` | Accepted |
| [ADR-009](./docs/decisions/ADR-009-slack-cursor-factory.md) | Slack intake + Cursor SDK agents | Accepted |
| [ADR-014](./docs/decisions/ADR-014-media-platform.md) | Jellyfin + arr media stack | Accepted |
| [ADR-015](./docs/decisions/ADR-015-s3-storage.md) | Garage S3, public and LAN URLs | Accepted |
| [ADR-016](./docs/decisions/ADR-016-obico-printer-monitoring.md) | Self-hosted Obico printer monitoring | Accepted |
| [ADR-018](./docs/decisions/ADR-018-tailscale-ssh-failover.md) | Tailscale SSH failover + mesh admin HTTP(S) (#119) | Accepted |
| [ADR-019](./docs/decisions/ADR-019-terraform-edge.md) | Terraform for CF Tunnel DNS/routes + Tailscale ACL | Accepted |
| [ADR-020](./docs/decisions/ADR-020-bac-ledger-sync.md) | BAC emails and statements → ledger sheet, no bank login | Proposed |

## Accepted answers (formerly open questions)

| # | Question | Decision |
| --- | --- | --- |
| 1 | WAN HTTPS | **Cloudflare Tunnel → Traefik** (edge TLS + HTTP origin); dual-path No-IP/LE until #120 — ADR-003 amended |
| 2 | SSH | **Hardened SSH** (keys only, fail2ban, UFW); primary remote path **Tailscale** (ADR-018); WAN SSH retired in #120 — ADR-006 |
| 3 | OS | **Ubuntu + Nix now**; no NixOS migration in v1 — ADR-001 |
| 4 | Factory board | **Git source of truth + GitHub Projects** board — ADR-004 |
| 5 | OSS timeline | **Public from day one** — scrub every commit |
| 6 | Domain / TLS | Prefer **explicit** `localpower…` / `media…` Tunnel CNAMEs (Universal SSL; no multi-level `*.localpower` without ACM) — ADR-019 / `terraform/edge`; Traefik remains in-cluster router |
| — | Secrets | **HashiCorp Vault** on k3s after cluster exists — ADR-007 |
| — | Host IDS | **Import `host-watch`** into `security/host-watch/` — ADR-005 |
| — | CD | **Argo CD** syncs from `main` — ADR-008 |
| — | Slack / unattended factory | **Socket Mode + plan PR gate + Cursor SDK** — ADR-009 |
| — | Hotspot / ISP outage SSH | **Tailscale mesh** for plain SSH; public HTTPS via Cloudflare Tunnel — ADR-018 + #118 |

## What to take from prior work

### `host-watch` — **import into this repo**

Purpose-built IDS for this exact remote-dev pattern (Cursor, Docker, Nix, Node).
Import under `security/host-watch/` (ADR-005); do not leave it as a permanent sibling dependency.

Phase 0:

- Copy/port code into `security/host-watch/` (preserve MIT notice).
- Install from the in-tree scripts + ntfy + linger.
- Maintain allowlists here as platforms (k3s, Traefik, Vault, Argo CD) come online.
- Deprecate `../host-watch` after the import is verified.

### `local-brain` — **requirements mining only**

Useful lessons to preserve in this plan:

- Internet exposure demands SSH hardening, fail2ban, firewall default-deny.
- Never publish admin UIs (e.g. pgAdmin) on `0.0.0.0`.
- Need alerting (email/Telegram ideas → prefer ntfy via host-watch for v1).
- Firmware/updates and ethernet-over-Wi-Fi recommendations still valid.

Do **not** continue growing `local-brain` as the platform home; supersede with `homelab-forge` runbooks.

### `dev-machine` — **sandbox seed**

Dockerfile prototyping Nix + direnv in a container maps cleanly to ADR-002 L1.
Reuse rather than invent a new base image narrative.

## Phased roadmap

Execute **in order**. Each phase has its own checklist file.

| Phase | Doc | Outcome |
| --- | --- | --- |
| 0 | [`docs/phases/phase-0-secure-baseline.md`](./docs/phases/phase-0-secure-baseline.md) | Public SSH hardened + firewall; **import + install** in-tree host-watch; inventory No-IP/forwards; **not** yet opening 80/443 |
| 1 | [`docs/phases/phase-1-nix-foundation.md`](./docs/phases/phase-1-nix-foundation.md) | Declarative user/host tooling via flakes |
| 2 | [`docs/phases/phase-2-sandbox-platform.md`](./docs/phases/phase-2-sandbox-platform.md) | Isolation profiles + Cursor-friendly DX |
| 3 | [`docs/phases/phase-3-k3s-platform.md`](./docs/phases/phase-3-k3s-platform.md) | k3s, Traefik, LE, Vault, **Argo CD**, demo Ingress |
| 4 | [`docs/phases/phase-4-agentic-factory.md`](./docs/phases/phase-4-agentic-factory.md) | ~~Git tasks + GitHub Projects + workers~~ → **superseded by ADR-012** |
| 5 | [`docs/phases/phase-5-portfolio-hardening.md`](./docs/phases/phase-5-portfolio-hardening.md) | OSS polish, CI, demo narrative |
| Post-5 | [ADR-012](./docs/decisions/ADR-012-cursor-my-machines.md) | **Cursor My Machines** (2026-09-01): native Slack/mobile/web + GitHub Issues |

### Suggested sequencing rationale

Security before ingress. Declarative tooling before sandboxes. Sandboxes before
agents that write code. Cluster (+ Vault + LE + Argo CD) before public demos.
Factory last so it lands on stable rails.

## Agent operating rules

1. Read this file + `docs/current-state.md` + relevant phase + ADRs before changing anything.
2. One phase per working session unless the human expands scope.
3. Prefer idempotent, documented changes; backup configs before editing sshd/UFW.
4. Never disable the firewall to “make k3s work.”
5. Update phase checkboxes and ADRs as work completes.
6. New public listener ⇒ update in-tree host-watch allowlists in the same change set.
7. Do not commit secrets; do not force-push; do not open 80/443 before Phase 0 exit criteria.
8. Assume the GitHub remote is or will be **public** — examples and placeholders only.
9. Cluster changes ship by merging to `main` for Argo CD to sync — do not bypass GitOps for steady-state deploys.

## Immediate next action (when execution is authorized)

**Post-Phase 5** (2026-09-01) — Migrated to Cursor My Machines (ADR-012).
Steady state: merge PRs to `main` for Argo CD, keep host-watch allowlists current,
create GitHub Issues for new work. Agent requests via Cursor Slack, mobile app, or cursor.com/agents.
