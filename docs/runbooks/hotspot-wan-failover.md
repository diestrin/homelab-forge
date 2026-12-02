# Hotspot WAN failover (Tailscale SSH)

Secondary WAN path when home ISP is down: put the NUC on a phone hotspot and
reach it with **plain SSH over Tailscale** (ADR-018). Public HTTPS during
outage uses the outbound **Cloudflare Tunnel** once DNS is cut over — see
[cloudflare-tunnel.md](./cloudflare-tunnel.md).

Public redaction: do not put auth keys, Tailscale API tokens, or home router
details in git. Private inventory stays under
`/media/diestrin/data/secrets/bootstrap/`.

## Prerequisites

On `localpower` (once):

```bash
./bootstrap                              # Home Manager: Tailscale CLI on PATH (no sudo)
./security/scripts/install-tailscale.sh  # Nix system-manager: package + tailscaled (TTY + sudo)
./security/scripts/ufw-tailscale.sh      # allow tailscale0 (+ optional UDP 41641); never disable UFW
sudo tailscale up --ssh=false            # interactive browser/login; no auth key in git
```

`install-tailscale.sh` wraps `./nix/scripts/apply-system-privileged.sh` so the
daemon comes from `nix/modules/system/tailscale.nix` (not apt).

`--ssh=false` keeps OpenSSH as the SSH server (ADR-006). MagicDNS should stay
on (Tailscale default) so clients can use a stable hostname.

Record the MagicDNS name and Tailscale IPv4 from:

```bash
tailscale status
tailscale ip -4
```

Prefer SSH as `diestrin@<MagicDNS>` (or `diestrin@100.x.y.z`).

On each operator laptop/phone that needs SSH during outages: install Tailscale,
join the same tailnet, then:

```bash
ssh diestrin@<MagicDNS>
```

Update host-watch (user config, no sudo): ensure `~/.config/host-watch/allowlists.toml`
includes the substrings/`100.64.0.0/10` peer from
`security/host-watch/config/allowlists.example.toml` (Tailscale section).

## Switch to phone hotspot

1. On the phone: enable hotspot; note the SSID (private).
2. On the NUC: connect Wi-Fi (`wlp0s20f3`) to the hotspot SSID. Prefer the
   desktop Network settings or `nmtui` if NetworkManager is available.
3. Confirm uplink is no longer the home LAN:

   ```bash
   ip -br addr show wlp0s20f3
   ip route | head -5
   curl -4 -fsS --max-time 5 https://ifconfig.me; echo
   ```

4. Confirm Tailscale is still up (mesh dials out; works behind CGNAT):

   ```bash
   sudo systemctl is-active tailscaled
   tailscale status
   ```

5. From a client **off the phone hotspot / off the home LAN**, verify SSH:

   ```bash
   ssh -o BatchMode=yes diestrin@<MagicDNS> 'hostname; tailscale ip -4'
   ```

Expect: session succeeds. Public HTTPS should still work via the outbound
Cloudflare Tunnel ([cloudflare-tunnel.md](./cloudflare-tunnel.md)) once DNS is
cut over. WAN SSH to the home ISP address must fail after #120
([wan-port-close.md](./wan-port-close.md)).

## Cursor / Claude / My Machines

| Client | Target during failover |
| --- | --- |
| Cursor Remote SSH | `diestrin@<MagicDNS>` (or Tailscale IP) — normal SSH, no ProxyCommand |
| Claude Code / plain `ssh` | Same |
| Cursor My Machines worker | Outbound HTTPS to Cursor; no inbound port. After uplink change, restart if stuck |

Worker reconnect (host user systemd; see [cursor-worker-systemd.md](./cursor-worker-systemd.md)):

```bash
systemctl --user status cursor-my-machines-worker.service
journalctl --user -u cursor-my-machines-worker.service -n 50 --no-pager
systemctl --user restart cursor-my-machines-worker.service
```

If logs say authentication required, on a TTY run `agent login` (or restore the
operator-held API key outside git), then restart the unit. Do not put
`CURSOR_API_KEY` in the repository.

Remote SSH sessions: reconnect Cursor to the Tailscale hostname after the
uplink flip; existing sessions over the old path will drop.

## Restore home ISP WAN

1. Reconnect `wlp0s20f3` to the home Wi-Fi (or bring ethernet `eno1` up if that
   is the intended primary).
2. Verify LAN addressing and default route back through the home router.
3. Check public path:

   ```bash
   dig +short localpower.diegobarahona.com
   curl -fsSI https://localpower.diegobarahona.com | head -3
   ```

4. Leave Tailscale running — durable out-of-band SSH even when ISP is healthy.
5. Restart the My Machines worker if agents were mid-flight during the cutover.

## UFW / host-watch checks

```bash
sudo ufw status verbose | rg -i 'tailscale|41641'
systemctl --user status host-watch.timer
# After install, one scan should not alert on tailscaled:
python3 -m host_watch  # or wait for the timer
```

Never `ufw disable` to “fix” Tailscale or hotspot networking.

## Out of scope

- Cloudflare Tunnel / Access for **SSH** (HTTPS-only tunnel is #118)
- Restoring `*.localpower.diegobarahona.com` on hotspot CGNAT via Funnel
  (public HTTPS uses Cloudflare Tunnel #118 when cut over)
- Tailscale Funnel as primary WAN (`PLAN.md` non-goal)
- Publishing Arr / Grafana on Cloudflare (mesh-only — #119 /
  [tailscale-admin-apps.md](./tailscale-admin-apps.md))
