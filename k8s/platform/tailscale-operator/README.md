# Tailscale Kubernetes Operator (mesh admin apps)

Exposes selected ClusterIP admin UIs on the Tailscale tailnet via
`ingressClassName: tailscale` (HTTPS MagicDNS). **Not** public WAN; **no**
Funnel. Issue: GitHub #119. Runbook:
[`docs/runbooks/tailscale-admin-apps.md`](../../../docs/runbooks/tailscale-admin-apps.md).

## Layout

| Piece | Path |
| --- | --- |
| Namespace + ExternalSecret + NetworkPolicies | this directory (Argo `tailscale-operator-manifests`) |
| Helm values | `helm/values.yaml` (Argo `tailscale-operator`) |
| Arr Ingresses | `k8s/apps/media/tailscale-ingress.yaml` |
| Grafana Ingress | `k8s/platform/metrics/grafana-tailscale-ingress.yaml` |

## Operator prerequisites (human)

1. Tailscale ACL tags: `tag:k8s-operator`, `tag:k8s`, `tag:homelab-admin` (see runbook).
2. OAuth client (Trust credentials) with Devices/Auth Keys/Services write, tagged `tag:k8s-operator`.
3. Vault: `secret/forge/tailscale` fields `oauth_client_id`, `oauth_client_secret`.

Do not `kubectl apply` or `helm install` in steady state — merge to `main` → Argo (ADR-008).
