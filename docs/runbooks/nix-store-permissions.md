# Repair single-user Nix store permissions

`localpower` uses the **single-user** Nix installer (no `nix-daemon`). The login
user must be able to create new entries under `/nix/store`. If that directory is
owned by `root:nixbld`, Home Manager and `./bootstrap` fail with:

```text
error: opening lock file '/nix/store/<hash>-<name>.lock': Permission denied
```

## Cause

Privileged Nix / system-manager runs (`sudo nix …`, `system-manager … --sudo`)
can flip `/nix/store` to the multi-user layout (`root:nixbld`, mode `1775`).
With no daemon and the user not in `nixbld`, subsequent user builds cannot open
or create `.lock` files.

A separate failure mode is an **incomplete store path** left beside a stale
build lock (interrupted fetch/build). Example seen after the Tailscale 1.104.7
bump: `/nix/store/…-tailscale-1.104.7` plus `…-tailscale-1.104.7.lock` while
`nix path-info` reports the path is not valid.

## Quick check

```bash
stat -c '%U:%G %a %n' /nix/store
# healthy single-user: diestrin:diestrin (or your login user), often 1775/0755
test -w /nix/store && echo writable || echo NOT_WRITABLE

# stale build locks / incomplete paths
find /nix/store -maxdepth 1 -name '*.lock' -printf '%u:%g %p\n'
```

## Repair (TTY sudo)

Restore directory ownership for single-user Nix, remove known incomplete
paths + locks, then re-run bootstrap:

```bash
# 1) Restore store directory ownership (required)
sudo chown "$(id -un):$(id -gn)" /nix/store

# 2) Drop incomplete Tailscale path + lock if still present
rm -rf /nix/store/m7iw0siw9apxmi3qfl7dj9qz7an673ig-tailscale-1.104.7
rm -f  /nix/store/m7iw0siw9apxmi3qfl7dj9qz7an673ig-tailscale-1.104.7.lock

# 3) Optional: same pattern for other invalid path+lock pairs
#    (claude-code example observed on localpower)
rm -rf /nix/store/l140nbr6m2iw5kl683m3c0z3p4xkcrqs-claude-code-2.1.292
rm -f  /nix/store/l140nbr6m2iw5kl683m3c0z3p4xkcrqs-claude-code-2.1.292.lock

# 4) Confirm and apply Home Manager
test -w /nix/store
cd /path/to/homelab-forge
./bootstrap
```

If you also need the daemon / system packages:

```bash
./bootstrap --system
# apply-system-privileged.sh restores /nix/store ownership after switch
sudo systemctl restart tailscaled   # when Tailscale changed
```

Do **not** disable UFW. Prefer `chown` of the store directory only (not a blind
`chown -R` of the entire store) unless you have root-owned path contents that
must be fixed individually.

## Prevention

- Prefer `./bootstrap` (user) and `./nix/scripts/apply-system-privileged.sh`
  (which restores store ownership after `system-manager --sudo`).
- Avoid ad-hoc `sudo nix build` / `sudo nix store …` on this host; they recreate
  the same ownership trap.
- `./bootstrap` refuses early if `/nix/store` is not writable and points here.
