# Close WAN ports (keep LAN + Tailscale SSH)

GitHub **#120**. Parent epic **#117**. After Cloudflare Tunnel public HTTPS
(#118 / #121 / #123) is proven, remove home-router WAN forwards to the NUC and
tighten UFW so SSH stays available from **LAN** and **Tailscale** only.

Public / redacted. Home WAN IP, exact forward table, and Google Home network
name stay in the private bootstrap inventory
(`/media/diestrin/data/secrets/bootstrap/inventory.private.md`) — never git.

## Preconditions (do not skip)

| Check | Expect |
| --- | --- |
| CF public HTTPS | `curl -fsSI https://localpower.diegobarahona.com` → **200** + `cf-ray` / `server: cloudflare` |
| Media / requests (optional) | HTTPS responds (302/307 OK) via CF, not only LAN |
| LAN SSH | `ssh diestrin@<LAN-IP>` from a home client works |
| Tailscale SSH | `ssh diestrin@<MagicDNS\|100.x>` works (ADR-018) |
| UFW still enabled | `sudo ufw status` → `Status: active` — **never** `ufw disable` |
| Second session | Keep an open SSH/console before changing UFW |

### Tailscale admin mesh (#119) — deferred note (Diego)

Live Arr/Grafana MagicDNS is **not** a hard gate for closing WAN **80/443**
once CF public HTTPS is healthy: those admin UIs were never meant to stay on
the router path. Closing WAN ports does **not** wait on Vault OAuth.

However, before treating #119 as done, Diego still must:

1. Merge ACL tags/grants from [`tailscale-admin-apps.md`](./tailscale-admin-apps.md) §1
2. Create OAuth client → `vault kv put secret/forge/tailscale …` (§2)
3. Enable Tailscale HTTPS certificates (§3)
4. Confirm Argo apps `tailscale-operator-manifests` / `tailscale-operator` exist
   and are Synced/Healthy; Ingress `ADDRESS` populated

Until then: Arr admin remains ClusterIP + `kubectl port-forward` / SSH tunnel.
Do **not** claim mesh admin HTTPS is live.

## Order of operations

1. Verify preconditions above (CF + LAN SSH + Tailscale SSH).
2. Apply host UFW reconcile (script below) — keep LAN SSH; drop world 80/443/22.
3. Smoke: CF HTTPS still 200; LAN SSH; Tailscale SSH.
4. **Diego / Google Home:** remove router port-forwards (checklist below).
5. From cellular (Tailscale off): public HTTPS via CF OK; home WAN IP `:80`/`:443`/`:22`
   (and any historical non-default SSH external port) time out.
6. Note date/time in the private ops log.

## UFW (host) — apply with rollback

Script (TTY + sudo):

```bash
# Optional override if LAN is not Google Wi-Fi 192.168.86.0/24:
#   LAN_CIDR=192.168.x.0/24 ./security/scripts/ufw-close-wan-keep-lan-ssh.sh
./security/scripts/ufw-close-wan-keep-lan-ssh.sh
```

What it does:

- Writes `backups/ufw-status-before-wan-close-<UTC>.txt` (gitignored)
- Deletes world `80` / `443` allows (Anywhere / `0.0.0.0/0` / `::/0` only)
- Deletes world `22` allows/limits
- Adds `ufw limit from <LAN_CIDR> to any port 22`
- Adds `ufw allow from 100.64.0.0/10 to any port 22` (Tailscale CGNAT SSH;
  defense in depth with `tailscale0`)
- Ensures `allow in/out on tailscale0` (mesh)
- Reloads UFW; **does not** disable it
- Does **not** touch k3s API `6443` (port match is anchored; older script
  builds that matched `443` inside `6443` are fixed)

Bootstrap default: `k8s/bootstrap/ufw-k3s.sh` now uses `OPEN_HTTP=0` so a future
bootstrap does not re-open world 80/443. Dual-path rollback only:
`OPEN_HTTP=1 ./k8s/bootstrap/ufw-k3s.sh`.

Phase 0 fresh hosts: `harden-ssh-ufw-fail2ban.sh` limits SSH to `LAN_CIDR` only
(no world `limit 22/tcp`).

### Restore k3s API allows (if a bad delete removed 6443)

If `ufw status numbered` is missing `6443` from localhost / LAN after a cutover,
re-add without reopening world HTTP(S):

```bash
# OPEN_HTTP=0 (default) re-adds CNI/flannel + 6443 localhost/LAN only
./k8s/bootstrap/ufw-k3s.sh
# Or surgically:
# sudo ufw allow from 127.0.0.1 to any port 6443 proto tcp comment 'k3s API localhost'
# sudo ufw allow from 192.168.86.0/24 to any port 6443 proto tcp comment 'k3s API LAN'
# sudo ufw reload
```

### MagicDNS SSH hangs but `tailscale ping` works

Often **Tailscale ACL**, not UFW: `tailscale metrics | grep inbound_dropped`
with `reason="acl"` means policy dropped TUN traffic before it hit
`tailscale0` (tcpdump stays empty). Restore a member→member mesh grant in
[Access controls](https://login.tailscale.com/admin/acls) (see
[`tailscale-admin-apps.md`](./tailscale-admin-apps.md) §1 /
`terraform/edge/acl.hujson`). Then ensure UFW allows CGNAT SSH:

```bash
sudo ufw allow from 100.64.0.0/10 to any port 22 proto tcp comment 'SSH Tailscale CGNAT (homelab-forge #120)'
sudo ufw reload
```

Stop using historical WAN SSH (`-p 44322` / home WAN IP) after this cutover.

### UFW rollback

```bash
# Re-open dual-path HTTP(S) if tunnel is down and you need LE / router path:
sudo ufw allow 80/tcp comment 'homelab-forge Ingress HTTP rollback'
sudo ufw allow 443/tcp comment 'homelab-forge Ingress HTTPS rollback'
# Temporary world SSH (prefer not; use Tailscale / LAN):
# sudo ufw limit 22/tcp comment 'SSH rate-limited rollback'
sudo ufw reload
# Or re-apply OPEN_HTTP=1 ./k8s/bootstrap/ufw-k3s.sh after restoring SSH rule
```

Compare against the numbered dump under `backups/` if a rule was deleted by
mistake. Physical console remains ultimate break-glass.

## Google router — port-forward removal (Diego)

Inventory forwards in the private file first. Typical historical set: TCP **80**,
TCP **443**, and WAN SSH (often a non-default external port → NUC `:22`).

### Google Nest Wifi / Google Wifi (Google Home app)

Exact labels vary slightly by generation; path is under Wi-Fi advanced settings:

1. Phone/tablet: open **Google Home**.
2. Tap **Wifi** / your home Wi-Fi network tile → gear **Settings**.
3. Open **Advanced networking** (or **Network settings** → **Advanced**).
4. Open **Port management** / **Port forwarding**.
5. Inventory every row pointing at the NUC (LAN IP from private inventory;
   hostname often `localpower`). Screenshot for the private ops log if useful.
6. Delete forwards for:
   - **80/tcp** (HTTP / ACME dual-path)
   - **443/tcp** (HTTPS dual-path)
   - **WAN SSH** (any external port → `:22`, including historical non-default)
7. Confirm **no DMZ host** pointing at the NUC; leave UPnP alone unless it
   recreated forwards (Nest often has limited UPnP — re-check Port management
   after a day).
8. Save / wait for the point to apply; do not factory-reset the router.

### After router change (cellular smoke)

From phone LTE with Tailscale **off**:

```bash
curl -fsSI https://localpower.diegobarahona.com | head -8   # 200 + cf-ray
# Expect timeout / refuse (do not publish the home WAN IP in git):
#   curl -m 5 -fsS http://<home-wan-ip>/
#   nc -zvw3 <home-wan-ip> 22
```

From home LAN: `ssh diestrin@<LAN-IP>` still works. From away: Tailscale SSH.

## host-watch / fail2ban

- Keep fail2ban for LAN/Tailscale brute-force noise; do not remove.
- host-watch allowlists already cover `tailscaled` / `cloudflared` examples
  (`security/host-watch/config/allowlists.example.toml`). No new host listener
  is required for this cutover.
- Never disable UFW to silence IDS.

## Related

- ADRs: [ADR-003](../decisions/ADR-003-k3s-ingress.md), [ADR-006](../decisions/ADR-006-public-ssh.md),
  [ADR-018](../decisions/ADR-018-tailscale-ssh-failover.md), [ADR-005](../decisions/ADR-005-host-watch-adoption.md)
- [network-exposure.md](./network-exposure.md), [cloudflare-tunnel.md](./cloudflare-tunnel.md),
  [hotspot-wan-failover.md](./hotspot-wan-failover.md), [tailscale-admin-apps.md](./tailscale-admin-apps.md)
- Scripts: `security/scripts/ufw-close-wan-keep-lan-ssh.sh`, `security/scripts/ufw-tailscale.sh`,
  `k8s/bootstrap/ufw-k3s.sh`
