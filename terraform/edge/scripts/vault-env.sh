#!/usr/bin/env bash
# Load Cloudflare + Tailscale provider credentials from Vault into the current
# shell. MUST be sourced (not executed as ./vault-env.sh):
#
#   source ./scripts/vault-env.sh
#   terraform plan
#
# Why source-safe: a previous version ran `set -euo pipefail` in the parent
# shell. After `source`, any later non-zero command in the interactive session
# would exit the shell (looks like the terminal "closed"). This script:
#   - snapshots and restores shell options when sourced
#   - uses `return` (never `exit`) when sourced
#   - treats missing optional keys (api_token, Tailscale fields) as warnings
#
# Requires for a successful load: vault CLI, VAULT_ADDR, VAULT_TOKEN
# (see docs/runbooks/vault.md). Never prints secret values.
# Writes a file only when EDGE_ENV_FILE is set (do not commit that file).

# BASH_SOURCE[0] != $0 when sourced.
_forge_ve_sourced=0
if [[ "${BASH_SOURCE[0]:-}" != "${0:-}" ]]; then
  _forge_ve_sourced=1
fi

_forge_ve_restore=
if [[ "${_forge_ve_sourced}" -eq 1 ]]; then
  _forge_ve_restore="$(set +o)"
fi

# Strictness only while this file runs; restored before return when sourced.
set -eu
set -o pipefail 2>/dev/null || true

_forge_ve_done() {
  local rc="${1:-0}"
  if [[ -n "${_forge_ve_restore:-}" ]]; then
    # shellcheck disable=SC1090
    eval "${_forge_ve_restore}" 2>/dev/null || { set +e; set +u; set +o pipefail 2>/dev/null || true; }
  fi
  unset -f _forge_ve_done 2>/dev/null || true
  unset _forge_ve_restore 2>/dev/null || true
  if [[ "${_forge_ve_sourced}" -eq 1 ]]; then
    unset _forge_ve_sourced 2>/dev/null || true
    return "${rc}"
  fi
  unset _forge_ve_sourced 2>/dev/null || true
  return "${rc}"
}

if [[ -z "${VAULT_ADDR:-}" ]]; then
  echo "vault-env.sh: VAULT_ADDR is unset (e.g. export VAULT_ADDR=http://127.0.0.1:8200)" >&2
  echo "  Tip: source this file (source ./scripts/vault-env.sh). Missing tokens warn; they do not close the terminal." >&2
  _forge_ve_done 1
  return $? 2>/dev/null || exit 1
fi

if [[ -z "${VAULT_TOKEN:-}" ]]; then
  echo "vault-env.sh: VAULT_TOKEN is unset (see docs/runbooks/vault.md)" >&2
  _forge_ve_done 1
  return $? 2>/dev/null || exit 1
fi

if ! command -v vault >/dev/null 2>&1; then
  echo "vault-env.sh: vault CLI not found on PATH" >&2
  _forge_ve_done 1
  return $? 2>/dev/null || exit 1
fi

CF_PATH="${FORGE_VAULT_CLOUDFLARE_PATH:-secret/forge/cloudflare}"

# Tailscale Vault path for Terraform (ACL needs policy_file scopes).
# Prefer secret/forge/tailscale-terraform when present so a prior `source` that
# loaded the k8s operator client (secret/forge/tailscale) does not break ACL.
# Override anytime: export FORGE_VAULT_TAILSCALE_PATH=secret/forge/…
_forge_ve_ts_default="secret/forge/tailscale"
_forge_ve_ts_tf="secret/forge/tailscale-terraform"
if [[ -n "${FORGE_VAULT_TAILSCALE_PATH:-}" ]]; then
  TS_PATH="${FORGE_VAULT_TAILSCALE_PATH}"
  echo "Tailscale Vault path: ${TS_PATH} (FORGE_VAULT_TAILSCALE_PATH)" >&2
elif vault kv get -field=oauth_client_id "${_forge_ve_ts_tf}" >/dev/null 2>&1; then
  TS_PATH="${_forge_ve_ts_tf}"
  echo "Tailscale Vault path: ${TS_PATH} (auto-detected TF OAuth; ACL-capable)" >&2
else
  TS_PATH="${_forge_ve_ts_default}"
  echo "Tailscale Vault path: ${TS_PATH} (k8s operator default)" >&2
  echo "  WARNING: operator OAuth (devices:core auth_keys services) cannot read ACLs" >&2
  echo "  (import.sh gets HTTP 404). Store a policy_file-scoped client at" >&2
  echo "  ${_forge_ve_ts_tf} or: export FORGE_VAULT_TAILSCALE_PATH=${_forge_ve_ts_tf}" >&2
  echo "  Then: unset TAILSCALE_OAUTH_CLIENT_ID TAILSCALE_OAUTH_CLIENT_SECRET && source again." >&2
fi
unset _forge_ve_ts_default _forge_ve_ts_tf

# Cloudflare: prefer api_token; fall back to env. Missing api_token = warn only.
if [[ -z "${CLOUDFLARE_API_TOKEN:-}" ]]; then
  _forge_ve_cf=""
  if _forge_ve_cf="$(vault kv get -field=api_token "${CF_PATH}" 2>/dev/null)"; then
    # Strip CR/LF from KV values (never print the token).
    _forge_ve_cf="${_forge_ve_cf//$'\r'/}"
    _forge_ve_cf="${_forge_ve_cf//$'\n'/}"
    export CLOUDFLARE_API_TOKEN="${_forge_ve_cf}"
    echo "CLOUDFLARE_API_TOKEN: loaded from ${CF_PATH} (api_token)" >&2
  else
    echo "CLOUDFLARE_API_TOKEN: missing — warning only (shell stays open)." >&2
    echo "  Create a Custom API Token first (see README):" >&2
    echo "  Account → Cloudflare Tunnel → Edit (account that owns the tunnel)" >&2
    echo "  Zone → DNS → Edit (specific zone: diegobarahona.com only)" >&2
    echo "  Then: vault kv patch ${CF_PATH} api_token='…'  # keep tunnel_token" >&2
  fi
  unset _forge_ve_cf
else
  echo "CLOUDFLARE_API_TOKEN: already set in environment" >&2
fi

if vault kv get -field=tunnel_token "${CF_PATH}" >/dev/null 2>&1; then
  echo "tunnel_token: present in ${CF_PATH} (for cloudflared ExternalSecret; not used by TF)" >&2
else
  echo "tunnel_token: missing in ${CF_PATH} (needed by k8s cloudflared, not by Terraform)" >&2
fi

# Always (re)load from the resolved Vault path so a stale operator client left
# in the environment does not win over secret/forge/tailscale-terraform.
_forge_ve_ts_id=""
if _forge_ve_ts_id="$(vault kv get -field=oauth_client_id "${TS_PATH}" 2>/dev/null)"; then
  _forge_ve_ts_id="${_forge_ve_ts_id//$'\r'/}"
  _forge_ve_ts_id="${_forge_ve_ts_id//$'\n'/}"
  export TAILSCALE_OAUTH_CLIENT_ID="${_forge_ve_ts_id}"
  echo "TAILSCALE_OAUTH_CLIENT_ID: loaded from ${TS_PATH}" >&2
else
  echo "TAILSCALE_OAUTH_CLIENT_ID: missing in ${TS_PATH} (warning only)" >&2
fi
unset _forge_ve_ts_id

_forge_ve_ts_sec=""
if _forge_ve_ts_sec="$(vault kv get -field=oauth_client_secret "${TS_PATH}" 2>/dev/null)"; then
  _forge_ve_ts_sec="${_forge_ve_ts_sec//$'\r'/}"
  _forge_ve_ts_sec="${_forge_ve_ts_sec//$'\n'/}"
  export TAILSCALE_OAUTH_CLIENT_SECRET="${_forge_ve_ts_sec}"
  echo "TAILSCALE_OAUTH_CLIENT_SECRET: loaded from ${TS_PATH}" >&2
else
  echo "TAILSCALE_OAUTH_CLIENT_SECRET: missing in ${TS_PATH} (warning only)" >&2
fi
unset _forge_ve_ts_sec

if [[ "${TS_PATH}" == "secret/forge/tailscale" ]]; then
  echo "Tailscale ACL needs OAuth scope policy_file (Write) plus companions" >&2
  echo "  devices:core:read and devices:posture_attributes (see README)." >&2
  echo "Operator client scopes devices:core auth_keys services alone are not enough." >&2
else
  echo "Using TF Tailscale OAuth from ${TS_PATH} (expect policy_file for ACL import)." >&2
fi

if [[ -n "${EDGE_ENV_FILE:-}" ]]; then
  umask 077
  {
    echo "# generated by vault-env.sh — do not commit"
    if [[ -n "${CLOUDFLARE_API_TOKEN:-}" ]]; then
      echo "export CLOUDFLARE_API_TOKEN=$(printf %q "${CLOUDFLARE_API_TOKEN}")"
    fi
    if [[ -n "${TAILSCALE_OAUTH_CLIENT_ID:-}" ]]; then
      echo "export TAILSCALE_OAUTH_CLIENT_ID=$(printf %q "${TAILSCALE_OAUTH_CLIENT_ID}")"
    fi
    if [[ -n "${TAILSCALE_OAUTH_CLIENT_SECRET:-}" ]]; then
      echo "export TAILSCALE_OAUTH_CLIENT_SECRET=$(printf %q "${TAILSCALE_OAUTH_CLIENT_SECRET}")"
    fi
  } >"${EDGE_ENV_FILE}"
  echo "Wrote ${EDGE_ENV_FILE} (mode 600)" >&2
fi

# Soft success after warnings so `source` does not surface a failing status that
# confuses interactive shells; hard gates live in ./scripts/import.sh.
_forge_ve_done 0
return 0 2>/dev/null || true
