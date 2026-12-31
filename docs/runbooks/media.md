# Media platform

Movies and TV on the forge: **Jellyfin** for playback, **Seerr** for
requests, **Prowlarr / Radarr / Sonarr / qBittorrent** for acquisition, and
**Bazarr** for subtitles. To add a person, see
[Family onboarding](#family-onboarding).
Decisions: [ADR-014](../decisions/ADR-014-media-platform.md). Epic: GitHub #60.

Steady-state deploy is merge to `main` → Argo CD Application `media` (ADR-008).
Do not `kubectl apply` these manifests.

## URLs and access

| Service | How to reach it |
| --- | --- |
| Jellyfin (public) | `https://media.diegobarahona.com` |
| Seerr (public) | `https://requests.diegobarahona.com` |
| Radarr (Tailscale) | `https://radarr.<tailnet>.ts.net` |
| Sonarr (Tailscale) | `https://sonarr.<tailnet>.ts.net` |
| Prowlarr (Tailscale) | `https://prowlarr.<tailnet>.ts.net` |
| qBittorrent (Tailscale) | `https://qbittorrent.<tailnet>.ts.net` |
| Bazarr (Tailscale) | `https://bazarr.<tailnet>.ts.net` |

Arr UIs stay **ClusterIP** with **Tailscale Ingress** only (GitHub #119) — not
Cloudflare, not Traefik public hostnames. Operator setup:
[tailscale-admin-apps.md](./tailscale-admin-apps.md). Fallback while the
operator OAuth/ACLs are pending:

```bash
kubectl -n media port-forward svc/radarr 7878:7878
kubectl -n media port-forward svc/sonarr 8989:8989
kubectl -n media port-forward svc/prowlarr 9696:9696
kubectl -n media port-forward svc/qbittorrent 8080:8080
kubectl -n media port-forward svc/bazarr 6767:6767
```

FlareSolverr stays ClusterIP (Prowlarr in-cluster only).

DNS: `media.diegobarahona.com` and
`requests.diegobarahona.com` follow the public path (No-IP / Cloudflare
Tunnel #118). A Traefik **DEFAULT CERT** (browser “invalid SSL”) means the
Let’s Encrypt HTTP-01 challenge has not finished — see Troubleshooting.

## Storage

Host path (data disk, same filesystem for hardlinks):

```text
/media/diestrin/data/forge/media/
  config/{jellyfin,radarr,sonarr,prowlarr,qbittorrent,jellyseerr,bazarr}/
  data/
    media/{movies,tv}/
    torrents/{incomplete,movies,tv}/
```

Inside every media pod that needs library + downloads, that tree is `/data`.
Radarr root folder: `/data/media/movies`. Sonarr: `/data/media/tv`.
qBittorrent default save path: `/data/torrents` with categories `movies` and
`tv`. No remote path mappings — every arr sees the same paths.

MVP disk: hundreds of GB free on the data volume is enough. Expansion is a
later epic item, not a blocker.

## Vault

Path `secret/forge/media` (KV v2; ESO key `forge/media`):

| Field | Use |
| --- | --- |
| `qbittorrent_webui_password` | qBittorrent WebUI (`admin` / this password) |
| `radarr_api_key` | `RADARR__AUTH__APIKEY` (≥ 20 chars) |
| `sonarr_api_key` | `SONARR__AUTH__APIKEY` |
| `prowlarr_api_key` | `PROWLARR__AUTH__APIKEY` |
| `jellyfin_api_key` | Created in Jellyfin after the wizard; store here for Seerr |

Create or rotate (never commit values):

```bash
kubectl -n forge-system port-forward svc/vault 8200:8200
export VAULT_ADDR=http://127.0.0.1:8200
export VAULT_TOKEN="$(cat /media/diestrin/data/secrets/vault/root.token)"
vault kv put secret/forge/media \
  qbittorrent_webui_password='…' \
  radarr_api_key='…' \
  sonarr_api_key='…' \
  prowlarr_api_key='…'
```

The ExternalSecret `media-secrets` does not read `jellyfin_api_key`, so the
wizard can finish before that field exists.

## Setup guide (first run)

Do these in order. Prefer Tailscale MagicDNS for Arr UIs when #119 is live;
otherwise use port-forwards (separate terminals). Open Vault once and leave
it running:

```bash
kubectl -n forge-system port-forward svc/vault 8200:8200
export VAULT_ADDR=http://127.0.0.1:8200
export VAULT_TOKEN="$(cat /media/diestrin/data/secrets/vault/root.token)"
```

Read a field with `vault kv get -field=<name> secret/forge/media` (never paste
values into git).

### 0. Health

```bash
kubectl -n forge-system get application media   # Synced / Healthy
kubectl -n media get pods,certificate           # 8/8 Running; both certificates Ready
curl -fsSI https://media.diegobarahona.com | head -5
```

If the certificate subject is `CN = TRAEFIK DEFAULT CERT`, wait or see
Troubleshooting. Reload the browser after it becomes Let’s Encrypt.

### 1. Jellyfin wizard (you are on Libraries)

Still in `https://media.diegobarahona.com/web/#/wizard/library`:

1. **Add media library → Movies.** Folder **`/data/media/movies`**. Leave
   English (or your metadata language). Next.
2. **Add media library → Shows.** Folder **`/data/media/tv`**. Do not add
   music/photos/books in this MVP.
3. Finish metadata language if asked.
4. **Remote Access:** keep remote access enabled. Turn **off** automatic port
   mapping (UPnP). The public URL is already Traefik + Let’s Encrypt.
5. Finish the wizard and sign in as the admin you created.

Then in the dashboard (gear):

1. **Playback → Transcoding** (or **Playback**): hardware acceleration
   **Intel QuickSync (QSV)**. Enable hardware encoding if shown.
2. **Networking:** published server URL
   `https://media.diegobarahona.com` (also set via
   `JELLYFIN_PublishedServerUrl`).
3. **API Keys:** create one named `jellyseerr`. Copy it, then run
   `vault kv patch secret/forge/media jellyfin_api_key='paste-here'`.
4. **Users:** one Jellyfin user per person. Do not share the admin account
   with family clients.

### 2. qBittorrent

```bash
kubectl -n media port-forward svc/qbittorrent 8080:8080
```

Open `http://127.0.0.1:8080`. User `admin`. Password:

```bash
vault kv get -field=qbittorrent_webui_password secret/forge/media
```

**Tools → Options → Downloads:**

- Default save path: `/data/torrents`
- Keep incomplete torrents in: `/data/torrents/incomplete`
- **Categories:** `movies` → save path `/data/torrents/movies`; `tv` →
  `/data/torrents/tv`

**Connection:** do not change the listen port to a host/UFW mapping. Outbound
peering is enough.

**BitTorrent:** set a finite share ratio (for example pause at ratio 2) so
the disk does not seed forever.

### 3. Prowlarr

```bash
kubectl -n media port-forward svc/prowlarr 9696:9696
```

`http://127.0.0.1:9696`. First-run auth: pick forms auth and an admin
password. API key is already injected (`prowlarr_api_key` in Vault) —
**Settings → General** should show it.

1. **Indexers:** add your torrent indexers (whatever you already have access
   to). Test each one.
2. **Settings → Apps → Add:**
   - Radarr: `http://radarr:7878`, API key
     `vault kv get -field=radarr_api_key secret/forge/media`
   - Sonarr: `http://sonarr:8989`, API key
     `vault kv get -field=sonarr_api_key secret/forge/media`
3. Sync / save so the indexers appear inside Radarr and Sonarr.

Cloudflare-protected indexers fail the test until they use the in-cluster
FlareSolverr proxy (`http://flaresolverr:8191`, ClusterIP only):

1. **Settings → Indexers → Indexer Proxies → Add → FlareSolverr.**
   Host `http://flaresolverr:8191`. Test, then save.
2. Edit the indexer that failed and select that proxy. Test again.

FlareSolverr only clears the browser check. An indexer you cannot log into,
or one that is down, still fails.

### 4. Radarr (movies)

```bash
kubectl -n media port-forward svc/radarr 7878:7878
```

`http://127.0.0.1:7878`. Authentication: set an admin login on first visit if
prompted. Confirm **Settings → General** API key matches Vault
`radarr_api_key`.

1. **Settings → Media Management:** add root folder `/data/media/movies`.
   Enable **Use Hardlinks instead of Copy**.
2. **Settings → Download Clients → qBittorrent:** host `qbittorrent`, port
   `8080`, user `admin`, Vault qBittorrent password. Category `movies`.
3. **Settings → Quality:** start with a 1080p profile; you can tighten later.
4. Optional: add one movie by name and hit Search to prove the indexer +
   download client path. It should land in `/data/media/movies` without a
   second copy under `/data/torrents` (hardlink).

### 5. Sonarr (TV)

```bash
kubectl -n media port-forward svc/sonarr 8989:8989
```

Same pattern as Radarr: root folder `/data/media/tv`, hardlinks on, download
client qBittorrent with category `tv`. API key = Vault `sonarr_api_key`.

### 6. Seerr (family requests)

Open `https://requests.diegobarahona.com`.

The on-disk config directory is still `config/jellyseerr`. Seerr migrates
those files on first boot. Do not rename that directory.

1. Jellyfin URL **`http://jellyfin:8096`** (cluster DNS, not the public
   hostname). API key = Vault `jellyfin_api_key`.
2. Sign in with your Jellyfin admin (or a dedicated request-admin user).
3. In Seerr settings, set the application URL to
   `https://requests.diegobarahona.com` so invite links use HTTPS.
4. Add **Radarr:** `http://radarr:7878` + `radarr_api_key`. Default root
   folder `/data/media/movies`, 1080p quality profile.
5. Add **Sonarr:** `http://sonarr:8989` + `sonarr_api_key`. Root
   `/data/media/tv`.
6. Request one title and watch it flow: Seerr → Radarr/Sonarr →
   qBittorrent → library folder → Jellyfin.

Family members request from that HTTPS URL after they have Jellyfin logins.
How to add one is under [Family onboarding](#family-onboarding). Radarr, Sonarr,
Prowlarr, qBittorrent, and Bazarr are operator-only.

### 7. Bazarr (subtitles)

Open `https://bazarr.<tailnet>.ts.net` from a tailnet device (fallback:
`kubectl -n media port-forward svc/bazarr 6767:6767`, then
`http://127.0.0.1:6767`). Bazarr starts without a login: set one first under
**Settings → General → Security** (Form authentication). Bazarr's own API key stays
in its UI. Nothing else in the cluster reads it. Radarr and Sonarr keys come
from Vault:

```bash
vault kv get -field=radarr_api_key secret/forge/media
vault kv get -field=sonarr_api_key secret/forge/media
```

In **Settings → General → Allowed hosts**, add `localhost`, `127.0.0.1`, and
`bazarr.<tailnet>.ts.net`. Keep `localhost` in that list: the health probes use
it. Leave **Trusted Networks** empty: Bazarr then accepts the HTTPS header from
the Tailscale proxy.

1. **Settings → Sonarr:** host `sonarr`, port `8989`, API key above. Both sides
   use `/data/media/tv`, so leave path mapping empty.
2. **Settings → Radarr:** host `radarr`, port `7878`, API key above. Path
   `/data/media/movies`. No path mapping.
3. **Settings → Languages:** add the languages you want, create a language
   profile, and make it the default for new series and movies. Titles already in
   the library do not get the default: assign it with **Mass Edit** on the
   Series and Movies pages.
4. **Settings → Providers:** enable a few subtitle providers and test them.
   Outbound 80/443 is already allowed for this pod.
5. Search one episode that is already in the library. The subtitle file should
   appear next to the video under `/data/media/tv`, not as a second copy of
   the video.

Do not add a public Ingress for Bazarr.

### 8. Playback smoke test

On a phone or PC, add the server
`https://media.diegobarahona.com`. Play something that needs a
transcode; Dashboard should show **QSV**. Chromecast: Cast from the Android
app, or install Jellyfin on Google TV / Android TV and use that app instead
of Cast.

## Streaming clients

- **Phone / PC (away from home):** Jellyfin Android/iOS/web against the
  public HTTPS URL. Create per-person Jellyfin users (no shared admin).
- **Chromecast (Cast button):** the Chromecast must reach that HTTPS URL
  (Cloudflare Tunnel → Traefik after #118 cutover; dual-path No-IP until then).
  LAN and remote both go through Traefik Ingress.
- **Chromecast with Google TV / Android TV / most smart TVs:** install the
  native Jellyfin app instead of Cast. Point it at the public URL (or the
  LAN Service IP only if you accept a split-horizon later).
- **QSV check:** play a title that needs a transcode (for example a high-bitrate
  file to a phone). Jellyfin Dashboard → **Playback** / **Active devices**
  should show **QSV**, not `VideoToolbox`/`vaapi` software fallback
  (`libx264`). `ls -l /dev/dri` inside the pod must show `card0` and
  `renderD128`. Host groups on this Ubuntu 24.04 node: `video` = 44,
  `render` = 993 (`getent group video render` after a reinstall).

## Family onboarding

Each person gets their own Jellyfin user and uses that same login on Seerr. They
do not get the admin account. Radarr, Sonarr, Prowlarr, qBittorrent, and Bazarr
are operator-only: do not share those addresses or add family members to the
tailnet for them.

### Create the Jellyfin user

In the Jellyfin dashboard (admin):

1. **Users → Add User.** Use the person's name. Set a password.
2. Library access: Movies and Shows only.
3. Leave every administration permission off, including managing the server.
4. Allow remote access so the account works away from home.

### What they install

Give them these two addresses and their username and password:

- Watch: `https://media.diegobarahona.com`
- Request: `https://requests.diegobarahona.com`

Clients:

- Phone or PC: the Jellyfin app, or the browser, pointed at the watch URL.
- Android TV, Google TV, or Chromecast with Google TV: the Jellyfin app from
  the store, same URL.
- A Chromecast that cannot install apps: Cast from the phone app. The
  Chromecast has to reach that same HTTPS URL.
- Optional phone client: Streamyfin, pointed at the same URL. Nothing changes
  on the server.

### Requests

1. They open the request URL and sign in with the Jellyfin username and
   password. Seerr creates the matching account on first login.
2. In Seerr, **Users:** confirm that account can request movies and
   series. Leave auto-approve off until you trust the account.
3. They request there and watch in Jellyfin after the file imports.

## host-watch and firewall

No new host bind. Traefik still owns 80/443; qBittorrent stays on the pod
network with outbound-only peering. Do **not** `ufw allow` a torrent port.

host-watch is a **user** systemd timer (`NoNewPrivileges=true`). Unprivileged
`ss -tpn` cannot name other users' sockets, so `row["process"]` is empty for
k3s-SNAT'd torrent peers and `[peers].ignore_process_substrings` does **not**
match. Leave that list empty here; do not run host-watch as root to make it
work. Findings are de-duplicated in state, so each new peer IP warns once.
Expect that noise after qBittorrent starts; it is not a new host listener.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Arr pods `CreateContainerConfigError` | Vault `secret/forge/media` missing fields; ESO `media-secrets` |
| Prowlarr/Radarr/Sonarr CrashLoop / probe 400 | Servarr host filtering rejects kubelet’s pod-IP Host header. Probes must send `Host: localhost` |
| Sonarr Tailscale MagicDNS 400 Invalid Hostname | `AllowedHosts` in config (or missing `SONARR__SERVER__ALLOWEDHOSTS=*`) rejects `sonarr.<tailnet>.ts.net`. Set Allowed Hosts to `*` (auth still required) |
| Traefik DEFAULT CERT / invalid SSL | Let’s Encrypt still pending. `kubectl -n media get challenge,certificate`. HTTP-01 **502** means Traefik cannot reach the ACME solver (NetworkPolicy `allow-acme-http01-from-ingress`) |
| Jellyfin cert `False` | DNS for `media.diegobarahona.com`; HTTP-01 on 80 |
| Seerr cert `False` | DNS for `requests.diegobarahona.com`; NetworkPolicy `allow-seerr-from-ingress`. The TLS secret is still named `jellyseerr-tls` |
| Duplicate disk use after import | Paths differ across pods; must all be `/data` on one hostPath |
| Software transcode | `/dev/dri` mount, supplemental groups 44/993, QSV enabled in Dashboard |
| Indexer works in Prowlarr but not Radarr | Prowlarr app sync; NetworkPolicy egress 80/443 |
| Indexer test fails on a Cloudflare check | Indexer proxy set to `http://flaresolverr:8191`; `kubectl -n media get pod -l app=flaresolverr` Running |
| Radarr says it cannot connect to qBittorrent | Host `qbittorrent`, port `8080`, user `admin`, Vault `qbittorrent_webui_password`. An empty login makes qBittorrent 5.2 return 401, which Radarr shows on the Host field |
| Stuck downloads | qBittorrent categories vs Radarr/Sonarr category names; completed-download handling |
| Bazarr cannot see the episode path | Radarr/Sonarr root folder must be `/data/media/...` inside the pod. Do not add a path mapping when both sides already use `/data` |
| Bazarr returns 400 on its Tailscale address | `bazarr.<tailnet>.ts.net` is missing from Settings → General → Allowed hosts. Use the port-forward to add it |
| Bazarr provider test fails | Pod has HTTP/HTTPS egress (`allow-egress-http-https` includes `bazarr`); provider enabled in Settings → Providers |
| Chromecast fails | Client and Chromecast using the public HTTPS URL; cert valid |

## Related

- [gitops.md](./gitops.md) — merge → Argo.
- [vault.md](./vault.md) — unseal, ESO.
- [operations.md](./operations.md) — cold start.
- [network-exposure.md](./network-exposure.md) — WAN / dual-path ports.
- [cloudflare-tunnel.md](./cloudflare-tunnel.md) — public HTTPS via Tunnel.
