# Cloudflare Tunnel (`cloudflared`)

GitOps leaf for public HTTPS via Cloudflare Tunnel → in-cluster Traefik
(GitHub #118, ADR-003 amendment). Argo Application: `cloudflare-tunnel`.

## Layout

| File | Role |
| --- | --- |
| `namespace.yaml` | `cloudflare` namespace |
| `externalsecret.yaml` | Vault `secret/forge/cloudflare` → Secret `cloudflared-token` |
| `deployment.yaml` | 2× `cloudflare/cloudflared` (pinned tag, token env) |
| `networkpolicy.yaml` | Deny-all + DNS + egress to CF edge + Traefik |

## Operator prerequisites

1. Tunnel token in Vault (never git) — see [`docs/runbooks/cloudflare-tunnel.md`](../../../docs/runbooks/cloudflare-tunnel.md).
2. Zero Trust public hostnames point at
   `http://traefik.kube-system.svc.cluster.local:80` (HTTP origin; edge TLS).
3. DNS CNAMEs to the tunnel (canary first) — dual-path until #120 closes WAN ports.

Do not `kubectl apply` this tree by hand in steady state (ADR-008).
