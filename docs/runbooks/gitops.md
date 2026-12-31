# GitOps with Argo CD (Phase 3)

Argo CD syncs cluster desired state from branch **`main`** (ADR-008).

## Bootstrap vs steady-state

| One-time (bootstrap) | Argo-managed |
| --- | --- |
| `k8s/bootstrap/install-k3s.sh` | `k8s/overlays/root` via Application `forge-root` |
| `k8s/bootstrap/ufw-k3s.sh` | `k8s/apps/forge-site` |
| `k8s/bootstrap/apply-cert-manager.sh` (+ ClusterIssuers) | Vault manifests, ESO store, monitoring stack |
| `k8s/bootstrap/apply-argocd.sh` | Child Applications under `k8s/overlays/root/applications.yaml` (`forge-site`, `family-agile-sync`, `bac-ledger-sync`, `media`, `cloudflare-tunnel`, monitoring stack) |
| `k8s/bootstrap/init-vault.sh` | — |
| `k8s/ci/` (in-cluster Actions runner) | — |

Steady-state: **merge to `main` → Argo syncs**. Do not `kubectl apply` managed apps by hand.

**Exception (TASK-010):** forge-site **PR previews** are ephemeral and live outside Argo.
Preview CI applies `k8s/preview/` templates to `forge-preview-*` namespaces only via the
in-cluster runner — see [`forge-site-preview.md`](./forge-site-preview.md). Previews must
never modify Application `forge-site` or steady-state manifests under `k8s/apps/forge-site/`.

## Merge gates on `main`

The repository ruleset `main` requires a PR with one approval **and** green status
checks before merge: all `ci.yml` jobs (flake check, markdown lint,
kustomize+kubeconform, factory task schema, shellcheck, actionlint) plus the
full-history gitleaks scan. Workers cannot merge around these gates; repo admins
retain bypass for emergencies. GitHub Actions never deploys **steady-state** workloads to
the cluster — Argo CD is the only steady-state deploy path (ADR-008). PR preview deploys
(TASK-010) are the documented exception and target `forge-preview-*` namespaces only.
Preview **deploy/cleanup** jobs stay skipped until the operator sets the repo variable
`FORGE_PREVIEW_ENABLED=true` after bootstrapping `k8s/ci/` — they are not merge-required
checks.

## Root Application

```bash
kubectl apply -f k8s/apps/root-app.yaml
```

- Repo: `https://github.com/diestrin/homelab-forge.git` (public — no deploy key for this repo).
- Path: `k8s/overlays/root`
- Automated sync + self-heal enabled for demo/platform leaves.

## UI access

Not anonymously public. From the NUC:

```bash
kubectl -n forge-system port-forward svc/argocd-server 8080:443
# Initial password:
kubectl -n forge-system get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d; echo
```

Browser: `https://localhost:8080` (accept self-signed). Change admin password after first login.

## Prove end-to-end

1. Change manifests under `k8s/apps/forge-site/` (or add a new app under `k8s/apps/`).
2. Merge to `main`.
3. Watch: `kubectl -n forge-system get application forge-site -w`
4. Confirm pod/config updates without manual apply.

## Troubleshooting sync

If `forge-root` stays `OutOfSync` with a `SyncError` on an **old** git revision after
`main` advanced (for example `monitoring.coreos.com/v1` not found), Argo may be retrying
a failed manifest from cache. Force a git refresh:

```bash
kubectl -n forge-system annotate application forge-root \
  argocd.argoproj.io/refresh=hard --overwrite
kubectl -n forge-system get application forge-root -w
```

After TASK-012, `monitoring` (Helm) must become `Synced`/`Healthy` before
`monitoring-manifests` can apply `PrometheusRule` resources. Loki (`loki`) and the
Alloy log shipper (`alloy`) live in the same `monitoring` namespace; they do not
use `spec.dependsOn` (the Application CRD here drops that field and would leave
`forge-root` OutOfSync). Sync-wave annotations order Alloy after Loki.

## Disaster recovery

1. Reinstall k3s (`k8s/bootstrap/README.md`).
2. Re-apply cert-manager + issuers, init/unseal Vault from offline backup.
3. Re-apply Argo CD + `k8s/apps/root-app.yaml`.
4. Argo reconciles the rest from `main`.
