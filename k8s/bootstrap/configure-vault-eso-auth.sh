#!/usr/bin/env bash
# Configure Vault Kubernetes auth for External Secrets (ADR-007, #90).
# Idempotent. Needs an unsealed Vault and the root token on the host.
#
# Vault validates each login with the client's own JWT (no stored reviewer
# token), so ServiceAccount forge-system/vault-eso-auth carries
# system:auth-delegator. See k8s/platform/external-secrets/.
set -euo pipefail

SECRETS_DIR="${SECRETS_DIR:-/media/diestrin/data/secrets/vault}"
ROOT_TOKEN_FILE="${ROOT_TOKEN_FILE:-$SECRETS_DIR/root.token}"
export KUBECONFIG="${KUBECONFIG:-$HOME/.kube/config}"

if [[ ! -r "$ROOT_TOKEN_FILE" ]]; then
  echo "error: cannot read $ROOT_TOKEN_FILE" >&2
  exit 1
fi

echo "==> Configuring Vault Kubernetes auth for External Secrets"
# The token goes in on stdin so it never appears in a process list.
kubectl -n forge-system exec -i deploy/vault -- sh -c '
  set -eu
  read -r VAULT_TOKEN
  export VAULT_TOKEN
  if ! vault auth list | grep -q "^kubernetes/"; then
    vault auth enable kubernetes
  fi
  vault write auth/kubernetes/config \
    kubernetes_host="https://kubernetes.default.svc" \
    kubernetes_ca_cert=@/var/run/secrets/kubernetes.io/serviceaccount/ca.crt \
    disable_local_ca_jwt=true
  vault write auth/kubernetes/role/external-secrets \
    bound_service_account_names=vault-eso-auth \
    bound_service_account_namespaces=forge-system \
    audience="https://kubernetes.default.svc.cluster.local" \
    token_policies=platform \
    token_ttl=15m \
    token_max_ttl=1h
' < <(tr -d '\n' <"$ROOT_TOKEN_FILE"; echo)

echo "OK: Vault role external-secrets accepts forge-system/vault-eso-auth"
