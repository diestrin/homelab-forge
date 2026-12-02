#!/usr/bin/env bash
# Discover Cloudflare DNS record IDs and print / optionally run terraform imports.
#
# Prerequisites:
#   - source ./scripts/vault-env.sh  (CLOUDFLARE_API_TOKEN + Tailscale OAuth)
#   - terraform.tfvars with cloudflare_zone_id
#   - terraform init
#
# Usage:
#   ./scripts/import.sh              # print import commands + suggested tfvars map
#   ./scripts/import.sh --apply      # terraform plan (import blocks) after writing dns ids hint
#   ./scripts/import.sh --legacy     # also print classic `terraform import` one-liners

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT}"

ACCOUNT_ID="${TF_VAR_cloudflare_account_id:-884d9115d0b7a1175c0712d86f23ec37}"
TUNNEL_ID="${TF_VAR_tunnel_id:-cff7eb98-4b08-439b-80ae-84315c4f1676}"
ZONE_ID="${TF_VAR_cloudflare_zone_id:-}"
APPLY=0
LEGACY=0

for arg in "$@"; do
  case "${arg}" in
    --apply) APPLY=1 ;;
    --legacy) LEGACY=1 ;;
    -h|--help)
      sed -n '2,16p' "$0"
      exit 0
      ;;
  esac
done

if [[ -z "${CLOUDFLARE_API_TOKEN:-}" ]]; then
  cat >&2 <<'EOF'
CLOUDFLARE_API_TOKEN is not set.

Create a Custom API Token BEFORE storing it (full table: terraform/edge/README.md):

  Cloudflare dashboard → My Profile → API Tokens → Create Token → Create Custom Token

  Permissions (exact dashboard rows):
    Account | Cloudflare Tunnel | Edit
    Zone    | DNS               | Edit

  Resource filters:
    Account Resources → Include → account that owns tunnel 884d9115… / homelab
    Zone Resources    → Include → Specific zone → diegobarahona.com

  Not required for this stack: Zero Trust Edit, Access apps, Zone Settings, Workers.

  1. vault kv patch secret/forge/cloudflare api_token='…'   # keep tunnel_token
  2. kubectl -n forge-system port-forward svc/vault 8200:8200 &
     export VAULT_ADDR=http://127.0.0.1:8200
     export VAULT_TOKEN="$(cat /media/diestrin/data/secrets/vault/root.token)"
     cd terraform/edge && source ./scripts/vault-env.sh
  3. Re-run this script.

Without the API token, Cloudflare import cannot run. Stop here.
EOF
  exit 2
fi

if [[ -z "${ZONE_ID}" && -f terraform.tfvars ]]; then
  ZONE_ID="$(awk -F'=|"' '/cloudflare_zone_id/ {for(i=1;i<=NF;i++) if($i ~ /^[a-f0-9]{32}$/) print $i}' terraform.tfvars | head -1 || true)"
fi

if [[ -z "${ZONE_ID}" ]]; then
  echo "Set cloudflare_zone_id in terraform.tfvars (or TF_VAR_cloudflare_zone_id)." >&2
  echo "Dashboard → diegobarahona.com → Overview → Zone ID." >&2
  exit 2
fi

HOSTS=(
  localpower.diegobarahona.com
  media.localpower.diegobarahona.com
  requests.localpower.diegobarahona.com
  obico.localpower.diegobarahona.com
  gbrain.localpower.diegobarahona.com
  s3.localpower.diegobarahona.com
)

echo "== Cloudflare tunnel / config (known IDs) =="
echo "import tunnel:  ${ACCOUNT_ID}/${TUNNEL_ID}"
echo "import config:  ${ACCOUNT_ID}/${TUNNEL_ID}"
if [[ "${LEGACY}" -eq 1 ]]; then
  echo "terraform import 'cloudflare_zero_trust_tunnel_cloudflared.public' '${ACCOUNT_ID}/${TUNNEL_ID}'"
  echo "terraform import 'cloudflare_zero_trust_tunnel_cloudflared_config.public' '${ACCOUNT_ID}/${TUNNEL_ID}'"
fi

echo
echo "== Discovering DNS record IDs in zone ${ZONE_ID} =="
# Do not use curl -f: we need the JSON error body on 403 (never print the token).
CF_DNS_BODY="$(mktemp)"
CF_ZONES_BODY="$(mktemp)"
trap 'rm -f "${CF_DNS_BODY}" "${CF_ZONES_BODY}"' EXIT

CF_DNS_HTTP="$(curl -sS -o "${CF_DNS_BODY}" -w '%{http_code}' \
  -H "Authorization: Bearer ${CLOUDFLARE_API_TOKEN}" \
  -H "Content-Type: application/json" \
  "https://api.cloudflare.com/client/v4/zones/${ZONE_ID}/dns_records?per_page=100" || true)"

# Diagnostic: how many zones can this token see? (0 ⇒ Zone Resources filter wrong)
CF_ZONES_HTTP="$(curl -sS -o "${CF_ZONES_BODY}" -w '%{http_code}' \
  -H "Authorization: Bearer ${CLOUDFLARE_API_TOKEN}" \
  -H "Content-Type: application/json" \
  "https://api.cloudflare.com/client/v4/zones?per_page=50" || true)"

python3 - "${CF_DNS_BODY}" "${CF_DNS_HTTP}" "${CF_ZONES_BODY}" "${CF_ZONES_HTTP}" \
  "${ZONE_ID}" "${LEGACY}" "${HOSTS[@]}" <<'PY'
import json, sys

dns_path, dns_http, zones_path, zones_http, zone_id, legacy = sys.argv[1:7]
hosts = sys.argv[7:]
legacy = legacy == "1"

def load(path):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception as e:
        return {"success": False, "errors": [{"message": f"non-JSON body ({type(e).__name__})"}]}

dns = load(dns_path)
zones = load(zones_path)
zone_list = zones.get("result") or []
zone_names = sorted({z.get("name") for z in zone_list if z.get("name")})
zone_ids = {z.get("id") for z in zone_list}

if dns_http != "200" or not dns.get("success"):
    errs = dns.get("errors") or []
    print(f"Cloudflare DNS list failed: HTTP {dns_http}", file=sys.stderr)
    for e in errs:
        print(f"  API error code={e.get('code')} message={e.get('message')}", file=sys.stderr)
        for c in e.get("error_chain") or []:
            print(f"    chain code={c.get('code')} message={c.get('message')}", file=sys.stderr)
    print(
        f"  Token zone visibility: HTTP {zones_http}, "
        f"{len(zone_list)} zone(s) listed"
        + (f" ({', '.join(zone_names)})" if zone_names else "")
        + ".",
        file=sys.stderr,
    )
    if zone_id not in zone_ids:
        print(
            f"  Zone id {zone_id} is NOT in the token's visible zones "
            "(or the token can see zero zones).",
            file=sys.stderr,
        )
    print(
        """
Likely cause: API token has Account → Cloudflare Tunnel (tunnel import works)
but is missing Zone access for diegobarahona.com.

Fix in Cloudflare dashboard (do not paste the token into chat/git):
  My Profile → API Tokens → (edit this token or Create Token → Create Custom Token)
  Permissions:
    Account | Cloudflare Tunnel | Edit
    Zone    | DNS               | Edit
  Resource filters (both required):
    Account Resources → Include → account that owns the tunnel
    Zone Resources    → Include → Specific zone → diegobarahona.com
      (Include All zones also works; Specific zone is preferred)
  Then: vault kv patch secret/forge/cloudflare api_token='…'  # keep tunnel_token
        source ./scripts/vault-env.sh && ./scripts/import.sh

See terraform/edge/README.md § Cloudflare API token permissions.
""",
        file=sys.stderr,
    )
    sys.exit(1)

by_name = {}
for rec in dns.get("result") or []:
    by_name.setdefault(rec.get("name"), []).append(rec)

print("dns_record_ids = {")
missing = []
for h in hosts:
    recs = by_name.get(h, [])
    cnames = [r for r in recs if r.get("type") == "CNAME"]
    pick = cnames[0] if cnames else (recs[0] if recs else None)
    if not pick:
        missing.append(h)
        print(f'  # "{h}" = "MISSING"')
        continue
    rid = pick["id"]
    print(
        f'  "{h}" = "{rid}",  # {pick.get("type")} → {pick.get("content")} '
        f'proxied={pick.get("proxied")}'
    )
    if legacy:
        print(
            f"# terraform import 'cloudflare_dns_record.public[\"{h}\"]' "
            f"'{zone_id}/{rid}'",
            file=sys.stderr,
        )
print("}")
if missing:
    print(
        "Missing DNS records (create via apply or dashboard): "
        + ", ".join(missing),
        file=sys.stderr,
    )
PY

echo
echo "== Tailscale ACL =="
if [[ -z "${TAILSCALE_OAUTH_CLIENT_ID:-}" || -z "${TAILSCALE_OAUTH_CLIENT_SECRET:-}" ]]; then
  echo "Tailscale OAuth env not set — source ./scripts/vault-env.sh" >&2
  echo "Also ensure the OAuth client (or API key) can read/write the policy file." >&2
  exit 3
fi

# Probe ACL scope
TOK="$(curl -fsS -u "${TAILSCALE_OAUTH_CLIENT_ID}:${TAILSCALE_OAUTH_CLIENT_SECRET}" \
  https://api.tailscale.com/api/v2/oauth/token -d grant_type=client_credentials \
  | python3 -c 'import sys,json; print(json.load(sys.stdin)["access_token"])')"
CODE="$(curl -s -o /tmp/ts-acl.json -w '%{http_code}' -H "Authorization: Bearer ${TOK}" \
  https://api.tailscale.com/api/v2/tailnet/-/acl)"
if [[ "${CODE}" != "200" ]]; then
  cat >&2 <<EOF
Tailscale ACL API returned HTTP ${CODE}.
Operator OAuth is usually devices:core + auth_keys + services — that is NOT enough.

Add these Trust credential scopes (dashboard → Write where noted; see README):
  Policy file                  → Write   (scope id: policy_file)
  Devices Core                → Read    (scope id: devices:core:read)   # companion
  Devices Posture Attributes  → Write   (scope id: devices:posture_attributes)  # companion
  # Import-only alternative: policy_file:read + devices:core:read + devices:posture_attributes:read

Prefer a separate OAuth client for Terraform so the k8s operator client stays least-privilege.
Then store credentials in Vault and:
  source ./scripts/vault-env.sh && re-run ./scripts/import.sh

Classic import once scopes work:
  terraform import tailscale_acl.tailnet acl

Then merge the live policy into acl.hujson before apply (resource replaces whole file).
EOF
  exit 3
fi

echo "ACL readable — import block id = acl"
if [[ "${LEGACY}" -eq 1 ]]; then
  echo "terraform import 'tailscale_acl.tailnet' acl"
fi
echo "Export live policy for merge:"
echo "  curl -fsS -H \"Authorization: Bearer \$TOK\" https://api.tailscale.com/api/v2/tailnet/-/acl > /tmp/acl-live.hujson"
echo "  # merge into acl.hujson, then terraform plan"

if [[ "${APPLY}" -eq 1 ]]; then
  echo
  echo "== terraform plan (import blocks) =="
  echo "Paste dns_record_ids into terraform.tfvars first, then:"
  echo "  terraform plan"
fi
