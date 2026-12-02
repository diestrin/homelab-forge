# ADR-019: Terraform for Cloudflare + Tailscale edge

- Status: Accepted
- Date: 2026-12-01
- Related: ADR-003 (Tunnel HTTPS), ADR-007 (Vault), ADR-008 (GitOps), ADR-015 (Garage S3), ADR-018 (Tailscale)

## Context

Hybrid access (#117) puts **public** HTTPS on Cloudflare Tunnel (#118) and
**admin** HTTP(S) on the Tailscale mesh (#119). Tunnel connectors and the
Tailscale Kubernetes Operator are already GitOps-managed under `k8s/`. The
Cloudflare zone DNS records, Zero Trust tunnel public hostname config, and
Tailscale policy file (tags/grants) were created in vendor UIs and are easy to
drift from runbooks.

The repo had no Terraform root. Secrets must stay in Vault (public repo). State
must not embed credentials in git.

## Decision

1. Add a Terraform root at **`terraform/edge/`** as the system of record for:
   - Cloudflare Zero Trust tunnel (import existing) + tunnel public hostname
     config targeting Traefik HTTP origin
   - Proxied DNS CNAMEs for **explicit** public hostnames
   - Tailscale tailnet policy file (`tailscale_acl`) for operator tags/grants
2. **Do not** manage multi-level wildcard DNS/certs (`*.localpower.diegobarahona.com`)
   in this root: Cloudflare Universal SSL covers one DNS label under the zone;
   Advanced Certificate Manager would be required for that wildcard. Public apps
   use **single-label** hostnames (`media.diegobarahona.com`,
   `requests.diegobarahona.com`, …) so Universal SSL covers edge TLS.
3. **Do not** move `cloudflared` Deployments or the Tailscale Operator Helm
   release into Terraform — those remain Argo CD / `k8s/` (ADR-008).
4. **Secrets:** providers authenticate via environment variables loaded from
   Vault (`secret/forge/cloudflare` `api_token`; `secret/forge/tailscale`
   OAuth fields). Never commit tokens or `terraform.tfvars` with secrets.
5. **State:** local backend by default (gitignored). Prefer Garage S3 (ADR-015)
   later with `-backend-config` from Vault — no state credentials in git.
6. **Import first** for already-created tunnel `cff7eb98-4b08-439b-80ae-84315c4f1676`,
   DNS records, and ACL. Document credential gaps when agents cannot import.

## Consequences

- Edge DNS/tunnel/ACL changes go through PR → review → `terraform plan/apply`
  on an operator workstation or future automation with Vault-backed env.
- Operators must add a Cloudflare API token to Vault (alongside `tunnel_token`)
  and ensure Tailscale OAuth (or API key) can read/write the policy file before
  ACL import works.
- PR previews use single-label `pr-<n>.diegobarahona.com` (same Universal SSL).
- Portfolio signal: IaC for SaaS edge, GitOps for cluster, Vault for secrets.

## Alternatives considered

- **Only dashboards / runbooks** — rejected; drift already happened across #118/#119.
- **Pulumi / Crossplane** — deferred; Terraform is enough and matches common CF/TS docs.
- **Terraform for k8s apps** — rejected for steady-state; Argo CD owns cluster (ADR-008).
