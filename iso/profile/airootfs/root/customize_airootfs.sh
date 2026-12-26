#!/usr/bin/env bash
# Runs inside the ISO chroot after all packages are installed.
set -euo pipefail

# ---------------------------------------------------------------------------
# D-Bus stubs: a live session must not show a keyring password prompt, and the
# cosmic portal backend is explicitly unused (Screenshot/ScreenCast go to wlr).
# Keep the packages installed so dependencies stay satisfied, but make their
# D-Bus activation targets no-ops in the *live* image.
#
# The real activation files are saved with a .cosmalia-original suffix so the
# installed system can get them back: cosmalia-postinstall restores each
# original over its stub and drops stubs with no original. Without this, an
# installed system would have no Secret Service and no COSMIC portal backend.
# ---------------------------------------------------------------------------
for svc in org.freedesktop.secrets org.freedesktop.impl.portal.desktop.cosmic; do
    service_file="/usr/share/dbus-1/services/$svc.service"
    if [[ -f "$service_file" ]]; then
        cp -a -- "$service_file" "$service_file.cosmalia-original"
    fi
done

cat >/usr/share/dbus-1/services/org.freedesktop.secrets.service <<'EOF'
[D-BUS Service]
Name=org.freedesktop.secrets
Exec=/usr/bin/true
EOF
chmod 0644 /usr/share/dbus-1/services/org.freedesktop.secrets.service

cat >/usr/share/dbus-1/services/org.freedesktop.impl.portal.desktop.cosmic.service <<'EOF'
[D-BUS Service]
Name=org.freedesktop.impl.portal.desktop.cosmic
Exec=/usr/bin/true
EOF
chmod 0644 /usr/share/dbus-1/services/org.freedesktop.impl.portal.desktop.cosmic.service

# ---------------------------------------------------------------------------
# cosmic-comp-traffic ships the COSMIC settings defaults as directories
# (defaults/keybindings.ron, tiling_exception_defaults/tiling-exceptions.ron),
# but cosmic-config reads the keys "defaults" and "tiling_exception_defaults"
# as RON *files* at <id>/v1/<key>. That mismatch logs
# 'GetKey("defaults", IsADirectory)' and drops all default keybindings.
# Flatten them to the paths the compositor (and cosmic-settings) actually read.
# ---------------------------------------------------------------------------
shortcuts=/usr/share/cosmic/com.system76.CosmicSettings.Shortcuts/v1
if [[ -d "$shortcuts/defaults" && -f "$shortcuts/defaults/keybindings.ron" ]]; then
    mv -f "$shortcuts/defaults/keybindings.ron" "$shortcuts/defaults.ron"
    rmdir "$shortcuts/defaults"
    mv -f "$shortcuts/defaults.ron" "$shortcuts/defaults"
fi
rules=/usr/share/cosmic/com.system76.CosmicSettings.WindowRules/v1
if [[ -d "$rules/tiling_exception_defaults" && -f "$rules/tiling_exception_defaults/tiling-exceptions.ron" ]]; then
    mv -f "$rules/tiling_exception_defaults/tiling-exceptions.ron" "$rules/tiling_exception_defaults.ron"
    rmdir "$rules/tiling_exception_defaults"
    mv -f "$rules/tiling_exception_defaults.ron" "$rules/tiling_exception_defaults"
fi

# ---------------------------------------------------------------------------
# pacman works in the live system (signed packages from Artix and Cosmalia).
# ---------------------------------------------------------------------------
pacman-key --init
pacman-key --populate artix

# Trust the signed [cosmalia] repository key so cosmalia-session-dinit and
# cosmic-comp-traffic verify in the live session and on the installed system.
cosmalia_key=/etc/pacman.d/cosmalia-repo.gpg
cosmalia_fpr=2CA9C0157338039326B8EBA5F346B6CF0A04CDCF
[[ -f "$cosmalia_key" ]] || {
    echo "cosmalia-repo.gpg not found at $cosmalia_key" >&2
    exit 1
}
if ! pacman-key --list-keys "$cosmalia_fpr" >/dev/null 2>&1; then
    pacman-key --add "$cosmalia_key"
fi
pacman-key --lsign-key "$cosmalia_fpr"

# A build host with a newer libalpm writes a `%INSTALLED_DB%` key into the
# local package database (e.g. for the two [cosmalia] packages). The Artix
# pacman in the image does not know that key and warns on every invocation
# ("unknown key %INSTALLED_DB% in local database"). Drop it from the records.
for desc in /var/lib/pacman/local/*/desc; do
    [[ -f "$desc" ]] || continue
    sed -i '/^%INSTALLED_DB%$/,+1d' "$desc"
done

# greetd is a daemon: PAM_TTY is not set, so pam_securetty refuses autologin
# and silently falls back to the greeter. Arch's greetd PAM stack ships it.
if [[ -f /etc/pam.d/greetd ]]; then
    sed -i '/pam_securetty\.so/d' /etc/pam.d/greetd
fi

# ---------------------------------------------------------------------------
# dinit wiring. Artix packages install the service definitions but do not
# necessarily enable them; under dinit "enabled" means a symlink in boot.d.
# ---------------------------------------------------------------------------
install -d -m 0755 /etc/dinit.d/boot.d

# System bus (elogind, greetd and Noctalia all need it).
ln -sfn ../dbus /etc/dinit.d/boot.d/dbus
# DHCP/DNS in the live session (Arch's systemd preset does this by default;
# under dinit the service must be enabled explicitly).
ln -sfn ../NetworkManager /etc/dinit.d/boot.d/NetworkManager
# greetd itself: depends-on login.target, takes vt1 and autologins liveuser.
ln -sfn ../greetd /etc/dinit.d/boot.d/greetd

# dinit-rc starts getty on tty1-6 by default; tty1 belongs to greetd.
rm -f /usr/lib/dinit.d/boot.d/agetty

# Serial console getty for the QEMU test harness (and for debugging on real
# hardware with console=ttyS0). /usr/lib/dinit.d/boot.d/agetty is gone, so
# create a standalone service instead.
# NOTE: no '@' in the name — dinit treats it as a template/instance separator
# and will not resolve "serial-getty@ttyS0" as a plain service name.
cat >/etc/dinit.d/serial-getty-ttyS0 <<'EOF'
type        = process
command     = /usr/lib/dinit/agetty-default ttyS0 115200 linux
restart     = true
depends-on  = login.target
termsignal  = HUP
smooth-recovery = true
EOF
chmod 0644 /etc/dinit.d/serial-getty-ttyS0
ln -sfn ../serial-getty-ttyS0 /etc/dinit.d/boot.d/serial-getty-ttyS0

# Time synchronization: Artix has no systemd-timesyncd. chrony/chrony-dinit
# ship no pacman install hook, so create the sysuser and state directory that
# systemd-sysusers/tmpfiles would normally provide, then enable chronyd.
if [[ -x /usr/bin/chronyd && -f /etc/dinit.d/chronyd ]]; then
    id chrony >/dev/null 2>&1 || \
        useradd -r -d /var/lib/chrony -s /usr/bin/nologin \
                -c "Network Time Protocol" chrony 2>/dev/null || true
    install -d -m 0755 -o chrony -g chrony /var/lib/chrony 2>/dev/null || \
        install -d -m 0755 /var/lib/chrony
    ln -sfn ../chronyd /etc/dinit.d/boot.d/chronyd
fi

# ---------------------------------------------------------------------------
# zram swap: Artix galaxy ships zramen and its dinit service, but the service
# is not enabled by the package. Append our values to the package's commented
# (backup) config — later assignments win, and this keeps working if upstream
# edits the reference comments — then link the service into boot.d.
# ---------------------------------------------------------------------------
if [[ -x /usr/bin/zramen && -f /etc/dinit.d/zramen ]]; then
    cat >>/etc/dinit.d/config/zramen.conf <<'EOF'

# Cosmalia defaults (appended by customize_airootfs.sh).
ZRAM_COMP_ALGORITHM=zstd
ZRAM_PRIORITY=32767
ZRAM_SIZE=100
ZRAM_MAX_SIZE=8192
ZRAMEN_QUIET=1
ZRAMEN_SWAPON_DISCARD=both
EOF
    ln -sfn ../zramen /etc/dinit.d/boot.d/zramen

    # Recommended zram tuning. dinit-rc's `sysctl` service runs
    # `sysctl --system` before pre-local.target, which zramen waits for.
    install -d -m 0755 /etc/sysctl.d
    cat >/etc/sysctl.d/99-cosmalia-zramen.conf <<'EOF'
vm.swappiness = 180
vm.watermark_boost_factor = 0
vm.watermark_scale_factor = 125
vm.page-cluster = 0
EOF
    chmod 0644 /etc/sysctl.d/99-cosmalia-zramen.conf
fi

# Noctalia's idle/lock integration must not suspend a live USB stick.
install -d -m 0755 /etc/elogind/logind.conf.d
cat >/etc/elogind/logind.conf.d/99-cosmalia.conf <<'EOF'
[Login]
HandleSuspendKey=ignore
HandleHibernateKey=ignore
HandleLidSwitch=ignore
EOF
chmod 0644 /etc/elogind/logind.conf.d/99-cosmalia.conf

# qemu-ga answers the QEMU Guest Agent probes used by the installer test
# harness. The package ships /etc/dinit.d/qemu-ga but does not enable it.
ln -sfn ../qemu-ga /etc/dinit.d/boot.d/qemu-ga

# userspawn copies its dinit.d with `cp -r --update=none`. Calamares (and some
# skel copiers) can leave an empty ~/.config/dinit.d/boot behind, which
# suppresses the whole boot.d set: no session dbus, pipewire, wireplumber or
# cosmic-settings-daemon (and therefore no audio). Force the real boot service
# on every login; the skel now ships a correct copy as well.
if [[ -f /etc/xdg/userspawn/userspawnrc ]]; then
    cat >/etc/xdg/userspawn/userspawnrc <<'EOF'
#!/bin/bash
cfgdir="${XDG_CONFIG_HOME:-$HOME/.config}/dinit.d"
mkdir -p "$cfgdir"
cp -rf --update=none /etc/xdg/userspawn/dinit.d/. "$cfgdir"/
cp -f /etc/xdg/userspawn/dinit.d/boot "$cfgdir/boot"
exec dinit --user
EOF
    chmod 0755 /etc/xdg/userspawn/userspawnrc
fi

# ---------------------------------------------------------------------------
# XDG user dirs. greetd has no user session service that would run
# xdg-user-dirs-update, so the standard mapping is shipped in /etc/skel and
# the directories are created here for both the live user and future users.
# ---------------------------------------------------------------------------
xdg_user_dirs=(Desktop Downloads Templates Public Documents Music Pictures Videos)
install -d -m 0755 /etc/skel/.config
for d in "${xdg_user_dirs[@]}"; do
    install -d -m 0755 "/etc/skel/$d"
done
if id liveuser >/dev/null 2>&1; then
    install -d -m 0755 -o liveuser -g liveuser /home/liveuser/.config
    cp -f /etc/skel/.config/user-dirs.dirs /home/liveuser/.config/user-dirs.dirs
    chown liveuser:liveuser /home/liveuser/.config/user-dirs.dirs
    for d in "${xdg_user_dirs[@]}"; do
        install -d -m 0755 -o liveuser -g liveuser "/home/liveuser/$d"
    done
fi

# ---------------------------------------------------------------------------
# Calamares installer assets and locale.
# Our /etc/calamares/ configs are safe to ship in the overlay: Artix Calamares
# installs its defaults under /usr/share/calamares/, not /etc/calamares/.
# ---------------------------------------------------------------------------
brand_dir=/usr/share/calamares/branding
if [[ -d "$brand_dir/default" && -d "$brand_dir/cosmalia" ]]; then
    cp -f "$brand_dir"/default/{banner.png,squid.png,languages.png,show.qml,stylesheet.qss} \
          "$brand_dir/cosmalia/" 2>/dev/null || true
fi
chmod 0755 /usr/local/bin/cosmalia-installer \
           /usr/local/bin/cosmalia-postinstall \
           /usr/local/bin/cosmalia-limine-install 2>/dev/null || true

# Calamares offers English as a language; generate its locale explicitly so
# the installed system can pick it too.
if [[ -f /etc/locale.gen ]]; then
    # The shipped /etc/locale.gen has trailing spaces after "UTF-8"; anchor
    # only on the comment prefix so this actually enables the entry.
    sed -i 's|^#en_US\.UTF-8 UTF-8[[:space:]]*$|en_US.UTF-8 UTF-8|' /etc/locale.gen
    grep -q '^en_US\.UTF-8 UTF-8' /etc/locale.gen && locale-gen >/dev/null 2>&1 || true
fi
