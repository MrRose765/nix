{ inputs, config, pkgs, ... }:

{
    imports = [
        ./apps/nvchad.nix
        ./apps/kitty.nix
        ./apps/zsh.nix
        ./apps/newsboat.nix
        ./apps/languagetool.nix
        ./apps/zathura.nix
        ./packages.nix
    ];

    home.username = "odoo";
    home.homeDirectory = "/home/odoo";
    home.stateVersion = "23.11";

    # session variables
    home.sessionVariables = {
        EDITOR="nvim";
        XDG_DATA_DIRS = "$HOME/.nix-profile/share:$XDG_DATA_DIRS";
        BROWSER = "zen";
        UV_PYTHON_PREFERENCE = "only-managed";
    };

    programs.git = {
        enable = true;
        settings = {
            user.name = "Cyril Moreau";
            user.email = "cymo@odoo.com";
            core.editor = "nvim";
            fetch.prune = true; # remove remote-tracking branches that no longer exist on the remote
            maintenance.auto = false; # Avoid running git maintenance on each pull
        };
    };

    systemd.user.services.autossh-tunnel-upgrade-test = {
        Unit = {
            Description = "AutoSSH tunnel to upgrade test server";
            After = [ "network.target" ];
        };
        Service = {
            ExecStart = "${pkgs.autossh}/bin/autossh -M 0 -N -F /home/odoo/.ssh/config tunnel-upgrade-test";
            Restart = "always";
            RestartSec = 10;
            Environment = "AUTOSSH_GATETIME=0";
        };
        Install.WantedBy = [ "default.target" ];
    };

    systemd.user.services.github-jail-proxy = {
        Unit = {
            Description = "mitmproxy enforcing GitHub read-only allowlist for Claude sandbox";
            After = [ "network.target" ];
        };
        Service = {
            ExecStart = "${pkgs.mitmproxy}/bin/mitmdump --listen-host 127.0.0.1 --listen-port 8080 --set connection_strategy=lazy --set block_global=false -s ${./scripts/github-jail-addon.py}";
            Restart = "always";
            RestartSec = 5;
        };
        Install.WantedBy = [ "default.target" ];
    };

    # The TrackPoint drifts and sends the cursor to a corner: disable it at login (X11 only)
    xdg.configFile."autostart/disable-trackpoint.desktop".text = ''
        [Desktop Entry]
        Type=Application
        Name=Disable TrackPoint
        Exec=${pkgs.xinput}/bin/xinput disable "TPPS/2 Elan TrackPoint"
        X-GNOME-Autostart-enabled=true
    '';

    programs.home-manager.enable = true; # let HM manage itself
}
