{ pkgs, ... }:
{
  # Tailscale SSH failover (ADR-018). Package + daemon via system-manager (Nix),
  # not apt. Auth stays interactive (`sudo tailscale up`); no keys in git.
  environment.systemPackages = [ pkgs.tailscale ];

  systemd.services.tailscaled = {
    enable = true;
    description = "Tailscale node agent (homelab-forge ADR-018)";
    documentation = [ "https://tailscale.com/docs/" ];
    wants = [ "network-pre.target" ];
    after = [
      "network-pre.target"
      "NetworkManager.service"
      "systemd-resolved.service"
    ];
    # system-manager.target is the supported hook on Ubuntu (numtide docs).
    wantedBy = [ "system-manager.target" ];
    path = [
      pkgs.procps
      pkgs.getent
      pkgs.kmod
    ];
    serviceConfig = {
      Type = "notify";
      ExecStart = "${pkgs.tailscale}/bin/tailscaled --state=/var/lib/tailscale/tailscaled.state --socket=/run/tailscale/tailscaled.sock --port=41641";
      ExecStopPost = "${pkgs.tailscale}/bin/tailscaled --cleanup";
      Restart = "on-failure";
      RuntimeDirectory = "tailscale";
      RuntimeDirectoryMode = "0755";
      StateDirectory = "tailscale";
      StateDirectoryMode = "0700";
      CacheDirectory = "tailscale";
      CacheDirectoryMode = "0750";
    };
  };
}
