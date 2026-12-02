# ADR-003: k3s + Traefik ingress on 80/443

## Status

Accepted (2026-08-06); **amended 2026-12-01** (Cloudflare Tunnel as primary public HTTPS — GitHub #118).

## Context

Need local Kubernetes suitable for a home server, with public HTTP(S) on 80/443.
Host has rootless Docker today; RAM/CPU are ample (62 GiB / 12 threads).
Home WAN path (v1): No-IP DDNS → home public IP → router port-forward → NUC.
Preferred public hostname: `localpower.diegobarahona.com` (or another subdomain
under the same zone if that name must stay SSH-only / No-IP-shaped).

## Decision

1. Install **k3s** (single-node initially) with:
   - Embedded **Traefik** ingress (default) unless Cilium/Gateway API is chosen later.
   - `local-path` storage pointing at a directory on `/media/diestrin/data/...`.
   - Disable components not needed (e.g. local ServiceLB if MetalLB/Traefik host ports suffice).
2. Bind host ports **80/443** exclusively via k3s/Traefik (or a thin host reverse proxy in front). Do not also bind host nginx/caddy on those ports.
3. **WAN model (amended 2026-12-01):** **Cloudflare Tunnel** is the **primary** path for public HTTPS hostnames. `cloudflared` (GitOps under `k8s/platform/cloudflare-tunnel/`) dials Cloudflare outbound and forwards to **Traefik** in-cluster (`http://traefik.kube-system.svc.cluster.local:80`), preserving `Host` so existing Ingress / NetworkPolicies / middlewares stay valid. Do **not** replace Traefik with Cloudflare’s Kubernetes ingress controller for v1. **Tailscale Funnel** remains rejected as public WAN. Router direct port-forward of 80/443 remains the **dual-path rollback** until cutover verification, then is retired by #120 (UFW/router close) — not by this amendment alone.
4. **TLS (amended):** Prefer **Cloudflare edge TLS** (Universal SSL) with **HTTP origin** to Traefik `web` for tunnel-fronted hosts (lowest moving parts). cert-manager + Let’s Encrypt HTTP-01 (`letsencrypt-prod`) remains for dual-path and any non-tunnel local needs; after WAN 80 closes, HTTP-01 for migrated hosts is retired or replaced (Origin CA / DNS-01) — document in the tunnel runbook. Do not put Origin CA private keys or CF API tokens in git (Vault only).
5. **Hostname:** prefer `localpower.diegobarahona.com` and `*.localpower.diegobarahona.com` for public apps. DNS for those names moves from No-IP/home A records to **proxied CNAME → `<tunnel-id>.cfargotunnel.com`** on a Cloudflare zone (operator cutover; canary forge-site first).
6. Coexistence with Docker:
   - Short term: keep rootless Docker for L1 sandboxes; k3s uses `containerd`.
   - Document IP ranges / iptables interaction; prefer **not** running a second cluster-ish runtime (minikube/kind) permanently.
7. Expose only Ingress-selected Services publicly; all other NodePorts/hostPorts denied by default firewall policy. Admin UIs (Arr, Vault, Argo, etc.) are **not** published on the Cloudflare tunnel (mesh/Tailscale path — #119).
8. Do not open WAN 80/443 until Phase 0 security gates pass and cert issuance is ready. After tunnel cutover, prefer **closing** WAN 80/443 (#120) rather than keeping them as the primary path.

## Consequences

- k3s is the right size for a NUC and looks professional in a portfolio.
- Must reconcile firewall (UFW) with k3s iptables/nft — known footgun; Phase 3 must test carefully.
- Rootless Docker + k3s is workable if responsibilities stay split (dev vs serve).
- Operator maintains a Cloudflare account/zone + tunnel token in Vault; No-IP + router 80/443 become optional rollback then removed (#120).
- Public HTTPS can survive home ISP / hotspot CGNAT (outbound tunnel) once DNS is on the tunnel — complements ADR-018 SSH failover.
- HTTP-01 requires port 80 reachable from the public internet during issuance/renewal; that dependency is removed for hosts that rely only on edge TLS after WAN close.
- Runbook: [`docs/runbooks/cloudflare-tunnel.md`](../runbooks/cloudflare-tunnel.md).
