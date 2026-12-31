# Vault (Phase 3)

HashiCorp Vault is the secrets system of record (ADR-007). Runs in `forge-system`
with file storage on a `local-path` PVC under `/media/diestrin/data/forge/k3s/local-path`.

## Access

- Service: `http://vault.forge-system.svc:8200` (ClusterIP only — **not** on Ingress).
- From the host:

```bash
kubectl -n forge-system port-forward svc/vault 8200:8200
export VAULT_ADDR=http://127.0.0.1:8200
export VAULT_TOKEN="$(cat /media/diestrin/data/secrets/vault/root.token)"
vault status
```

Or SSH tunnel from a laptop: `ssh -L 8200:127.0.0.1:8200 localpower` then port-forward on the NUC.

## Init / unseal (single-node)

Bootstrap: `./k8s/bootstrap/init-vault.sh`

- Shamir: **1 share / threshold 1** (homelab).
- Init JSON (unseal key + root token): `/media/diestrin/data/secrets/vault/init.json` (mode 600).
- **Back up `init.json` offline.** Never commit it.

After every reboot Vault seals. `forge-vault-unseal.service` (install with
`sudo ./k8s/bootstrap/install-vault-unseal.sh`) unseals from `init.json` and
restarts External Secrets so the store does not stay cached as sealed.

Manual fallback:

```bash
kubectl -n forge-system port-forward svc/vault 8200:8200 &
export VAULT_ADDR=http://127.0.0.1:8200
vault operator unseal "$(jq -r '.unseal_keys_b64[0]' /media/diestrin/data/secrets/vault/init.json)"
```

Phase 3 verified: `vault operator seal` then unseal with the stored key succeeds; Ingress HTTPS continues via Traefik while Vault is sealed (demo app does not depend on Vault for serving).

## Policies (examples in git)

| Policy | Path | Use |
| --- | --- | --- |
| `platform` | `secret/data/forge/*`, `secret/data/family-agile/*` | Operators / ESO |
| `ci-deployer` | `secret/data/forge/ci/*` | CI read |
| `agent` | `secret/data/forge/agents/*` | AppRole for Phase 4 workers |

AppRole role: `forge-agent` (15m login token; non-expiring `secret_id` on the host
file). Worker login helper:
[`factory/scripts/vault-agent-login.sh`](../../factory/scripts/vault-agent-login.sh).
GitHub bot identity: [`factory/scripts/github-app-token.sh`](../../factory/scripts/github-app-token.sh)
reads `secret/forge/agents/github` (`app_id`, `private_key`, optional `client_id` /
`client_secret` / `installation_id`) and mints an installation token (see
[`factory.md`](./factory.md)).

Slack + Cursor SDK (ADR-009):

| Vault path | Fields (examples) | Use |
| --- | --- | --- |
| `secret/forge/agents/slack` | `bot_token`, `app_token`, `signing_secret`, `allowlist_user_ids` | Socket Mode orchestrator |
| `secret/forge/agents/cursor` | `api_key` | Cursor SDK orchestrator + worker |

`forge-agent` AppRole already covers `secret/data/forge/agents/*`. Fetch Cursor key:
[`factory/scripts/fetch-cursor-key.sh`](../../factory/scripts/fetch-cursor-key.sh).

## ESO

`ClusterSecretStore/vault-backend` logs in with Vault Kubernetes auth, so there is
no stored token to expire. External Secrets mints a short-lived token for
ServiceAccount `forge-system/vault-eso-auth`, and Vault role `external-secrets`
exchanges it for a 15-minute Vault token with the `platform` policy. Vault checks
the login against the Kubernetes API with that same token, which is why the
account is bound to `system:auth-delegator`.

The Vault side is not GitOps. Apply it, or repair it, with an unsealed Vault:

```bash
./k8s/bootstrap/configure-vault-eso-auth.sh
kubectl get clustersecretstore vault-backend   # Ready True
kubectl get externalsecret -A                  # all SecretSynced
```

Alert `ForgeSecretStoreNotReady` (A9) fires when the store has not been Ready for
more than 10 minutes. A login error naming `permission denied` usually means the
role is missing or its bound account, namespace or audience does not match
[`cluster-secret-store.yaml`](../../k8s/platform/external-secrets/cluster-secret-store.yaml).

### Cutover from the static token (once)

1. Before merging, run the script above from a checkout of the branch. It only
   adds an auth method and a role; the old token is untouched.
2. Merge. Argo CD `forge-root` syncs the ServiceAccount, binding and store.
3. Check the store and every ExternalSecret with the commands above.
4. Delete the unused Secret: `kubectl -n forge-system delete secret vault-eso-token`.

Rollback: revert the merge. The old store then needs a new token in
`vault-eso-token`. Vault caps token lifetimes at 768h (32 days) by default, even
when a longer `-period` is requested.

Examples of what syncs:

| ExternalSecret (namespace) | Vault path | Use |
| --- | --- | --- |
| `monitoring/alertmanager-*` | `secret/forge/ntfy`, `secret/forge/alerts/slack` | Alertmanager → ntfy + Slack ops |
| `monitoring/grafana-admin` | `secret/forge/grafana` | Grafana admin login |
| `forge-system/forge-postgres` | `secret/forge/postgres` | Platform Postgres |
| `media/media-secrets` | `secret/forge/media` | qBittorrent password + Servarr API keys (ADR-014) |
| `storage/garage-secrets` | `secret/forge/garage` | Garage RPC secret + admin token (ADR-015) |
| `obico/obico-secrets`, `obico/obico-db` | `secret/forge/obico` | Django secret key + database URL (ADR-016) |
| `ledger/ledger-sync-secrets` | `secret/forge/ledger` | Google OAuth, sheet, account map, senders and subjects (ADR-020) |
| `cloudflare/cloudflared-token` | `secret/forge/cloudflare` (`tunnel_token`) | Cloudflare Tunnel connector (#118) |
| `tailscale/operator-oauth` | `secret/forge/tailscale` (`oauth_client_id`, `oauth_client_secret`) | Tailscale Kubernetes Operator (#119) |
| *(Terraform env, not ESO)* | `secret/forge/cloudflare` (`api_token`) | `terraform/edge` Cloudflare provider (ADR-019) |
| *(Terraform env, not ESO)* | `secret/forge/tailscale-terraform` (`oauth_client_id`, `oauth_client_secret`, `policy_file` scopes) | `terraform/edge` Tailscale provider / ACL (ADR-019; auto via `vault-env.sh`) |

Family Agile sync reads
`secret/family-agile/notion` (`token`) and `secret/family-agile/habitica`
(`<member>_user` and `<member>_key` for each account).

After unseal, if the store stays `Ready=False` with "Vault is sealed", restart
the operator so it re-validates (the boot unit already does this):

```bash
kubectl -n default rollout restart deploy/external-secrets
kubectl get clustersecretstore vault-backend   # Ready True
```

## Bootstrap migration

After secrets live in Vault, remove plaintext leftovers under
`/media/diestrin/data/secrets/bootstrap/` except age key / inventory notes needed
for disaster recovery. Keep Vault unseal material forever offline.
