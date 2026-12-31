# Media platform — Jellyfin + arr stack + Bazarr (ADR-014)

Operator runbook: [`docs/runbooks/media.md`](../../../docs/runbooks/media.md).
Mesh Arr admin: [`docs/runbooks/tailscale-admin-apps.md`](../../../docs/runbooks/tailscale-admin-apps.md)
(`tailscale-ingress.yaml`, GitHub #119).

Argo CD Application `media` syncs this directory from `main`. Do not
`kubectl apply` it.
