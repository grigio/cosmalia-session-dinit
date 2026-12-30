# Cosmalia

**A modern minimal Linux session and distro based on Noctalia, cosmic-comp and Artix Linux with dinit.**

![Cosmalia Desktop](./cosmalia-session-dinit.png)

![Cosmalia demo](./cosmalia-htop.gif)

**Cosmalia** is a lightweight Linux session and distribution based on [Artix Linux](https://artixlinux.org/) with the [dinit](https://github.com/davmac314/dinit) init system. It combines the [cosmic-comp-traffic](https://github.com/grigio/cosmic-comp-traffic) Wayland compositor with the [Noctalia](https://github.com/noctalia-dev/noctalia) shell and stays under 1 GB of RAM.

It is available in two forms:

- **Cosmalia Linux**: a standalone, installable x86-64 live ISO with an offline Calamares installer and Limine (BIOS and UEFI). Download it from the [Releases page](https://github.com/grigio/cosmalia-session-dinit/releases).
- **Cosmalia Session** (`cosmalia-session-dinit`): the same desktop packaged as an XDG session for existing Artix Linux installations running dinit.

The live image uses only Artix repositories (`system`, `world`, `galaxy`) plus the signed [`[cosmalia]` package repository](https://github.com/grigio/cosmalia-repo), which provides `cosmalia-session-dinit`, `cosmic-comp-traffic` and `tinyasr-blood`. For the systemd variant on Arch Linux/CachyOS, see [cosmalia-session](https://github.com/grigio/cosmalia-session).

## Project at a glance

| | |
|---|---|
| **Distribution** | Cosmalia |
| **Base** | [Artix Linux](https://artixlinux.org/) (rolling, systemd-free) |
| **Init** | [dinit](https://github.com/davmac314/dinit) |
| **Desktop** | COSMIC compositor ([cosmic-comp-traffic](https://github.com/grigio/cosmic-comp-traffic)) + [Noctalia](https://github.com/noctalia-dev/noctalia) shell |
| **Architecture** | x86-64 |
| **Packages** | pacman (Artix repositories + signed `[cosmalia]` repository) |
| **Bootloader** | [Limine](https://limine-bootloader.org/) (BIOS + UEFI) |
| **Installer** | Calamares, offline |
| **Project website** | https://github.com/grigio/cosmalia-session-dinit |
| **Documentation** | This README and [`iso/README.md`](iso/README.md) |
| **Support / bugs** | [GitHub Issues](https://github.com/grigio/cosmalia-session-dinit/issues) |
| **Install media** | [GitHub Releases](https://github.com/grigio/cosmalia-session-dinit/releases) |
| **License** | MIT ([LICENSE](LICENSE)) |

## Download and install

### Live ISO

Every GitHub release attaches the live ISO, the session package and the package checksums. See the [Releases page](https://github.com/grigio/cosmalia-session-dinit/releases) for the latest files and release notes.

**Requirements**

- x86-64 PC with UEFI or legacy BIOS (boot with Secure Boot disabled)
- USB flash drive
- 2 GB RAM minimum; the `copytoram=y` entry needs more because it loads the image into RAM
- A disk to install to (the installer erases the selected disk)

**Write the latest ISO to a USB stick**

Download the ISO from the [Releases page](https://github.com/grigio/cosmalia-session-dinit/releases), then write it to a USB stick:

```sh
# Replace /dev/sda with your USB device and adjust the ISO path; check with lsblk first.
sudo dd if=/path/to/cosmalia-*.iso of=/dev/sda \
     bs=1M status=progress conv=nocreat oflag=direct
sudo sync
```

**Boot and install**

The Limine menu offers a normal entry and a safe `copytoram=y` entry for slow USB media. The live image autologins as `liveuser` into Cosmalia. To install, launch **Install Cosmalia** from the application menu or run `cosmalia-installer`. The offline installer copies the running system to disk and sets up Limine and dinit; no network connection is required.

The image includes the Artix kernel, firmware and microcode, dinit services, greetd/tuigreet, cosmic-comp-traffic, Noctalia, COSMIC Settings, cosmic-files, Alacritty, ungoogled-chromium, Octopi, cosmic-screenshot, fastfetch, tinyasr-blood with wtype, portals, NetworkManager, PipeWire/WirePlumber, chrony, zramen and Calamares. See [`iso/README.md`](iso/README.md) for build and hardware details.

### Session package

For an existing Artix Linux system, install the session and compositor from the signed [Cosmalia package repository](https://github.com/grigio/cosmalia-repo). The package is `arch=any` and runs on baseline x86-64; it installs the launcher, XDG session entry, dinit user services and greeter helper.

Import and locally trust the repository signing key once:

```sh
curl -fsSLO https://grigio.github.io/cosmalia-repo/cosmalia-repo.gpg
sudo pacman-key --add cosmalia-repo.gpg
sudo pacman-key --lsign-key 2CA9C0157338039326B8EBA5F346B6CF0A04CDCF
```

Add the repository to `/etc/pacman.conf`:

```ini
[cosmalia]
SigLevel = Required
Server = https://grigio.github.io/cosmalia-repo/x86_64
```

Then sync and install:

```sh
sudo pacman -Syu
sudo pacman -S cosmic-comp-traffic cosmalia-session-dinit
```

Alternatively, `./scripts/install.sh` copies the files from the checkout (`--default` also selects Cosmalia in gtkgreet). Nothing edits `/etc/greetd` unless you pass `--default` or run `sudo cosmalia-session-default`. Greeters reading `/usr/share/wayland-sessions` list Cosmalia automatically; for gtkgreet use `sudo cosmalia-session-default --list` to add it without changing the default.

## Stack

| Component | Role |
|-----------|------|
| `cosmic-comp-traffic` | COSMIC Wayland compositor (`--no-xwayland`), provides `/usr/bin/cosmic-comp` |
| `noctalia` | Bar, dock, launcher, notifications, lock, idle, MPRIS, polkit agent |
| `cosmic-settings-daemon` | Live theme and keybinding changes |
| `xdg-desktop-portal-cosmic` | File chooser, settings, access, remote desktop |
| `xdg-desktop-portal-wlr` | Screen capture (OBS) via `ext_image_copy_capture` |
| `xdg-desktop-portal-gtk` | Fallback for Print/Account/Email and others |
| `polkit`, `gnome-keyring` | Policy daemon/agent and Secret Service |
| `cosmalia-session` | Launcher, XDG entry, dinit user services, greeter helper |

Not included: `voxtype`, `syncthing`, `gvfs`, `polkit-gnome`.

The session exports `XDG_CURRENT_DESKTOP=cosmalia:COSMIC`, selecting the cosmic portal backend while `cosmalia-portals.conf` takes precedence.

## Installed files

| Path | Purpose |
|------|---------|
| `/usr/bin/cosmalia-session` | Launcher: compositor, Wayland socket, session env, portals, dinit target |
| `/usr/share/wayland-sessions/cosmalia.desktop` | XDG session entry |
| `/usr/share/xdg-desktop-portal/cosmalia-portals.conf` | Portal routing: cosmic, wlr for screen capture, GTK fallback |
| `/etc/xdg/xdg-desktop-portal-wlr/cosmalia` | Screen capture config (`chooser_type=none`, fixed `output_name`) |
| `/etc/udev/rules.d/99-cosmalia-backlight.rules` | Backlight write access for the `video` group |
| `/etc/udev/rules.d/99-cosmalia-drm.rules` | `/dev/dri/*` access for `video` before a seat is registered |
| `/usr/share/polkit-1/rules.d/cosmalia-session.rules` | Allows local admins to change Wi-Fi |
| `/etc/dinit.d/user/cosmalia-session.target` | Session target, `depends-ms` on the services below |
| `/etc/dinit.d/user/noctalia` | Noctalia service (`restart=on-failure`) |
| `/etc/dinit.d/user/cosmic-settings-daemon` | Settings daemon (`restart=on-failure`) |
| `/usr/bin/cosmalia-session-default` | Opt-in greeter default helper |

## Session and services

Started by the launcher or supervised by dinit:

| Process | Notes |
|---------|-------|
| `cosmic-comp --no-xwayland` | Compositor, started before the Wayland socket exists |
| `noctalia` | Shell, stopped when the session target stops |
| `cosmic-settings-daemon` | Config watchers, same lifecycle |
| `xdg-desktop-portal` + `xdg-desktop-portal-cosmic` | Restarted per login to avoid a stale `WAYLAND_DISPLAY` |

Already covered without a session entry: `dbus-daemon`, `pipewire`/`wireplumber`, `gnome-keyring-daemon`, `gvfs`/`xdg-document-portal`, `upower`, `power-profiles-daemon` and `NetworkManager`.

Portals are D-Bus activated, not dinit units. The launcher publishes the session environment (Wayland, session type and IDs, XDG base dirs) to D-Bus activation and the dinit user manager so Noctalia, services and portals resolve the same Wayland socket, config and state paths as the shell. Standard XDG user directories are mapped from the first login.

The session target is `internal` and uses `depends-ms` on `noctalia` and `cosmic-settings-daemon`; services do not depend back on it because dinit rejects cycles. After an in-place package upgrade, run `dinitctl --user reload <svc>` or restart the session.

Accessibility is intentionally disabled (`NO_AT_BRIDGE=1`, `QT_ACCESSIBILITY=0`); screen readers are not supported. greetd leaves `LANG` unset, so the launcher defaults it to `en_US.UTF-8`.

**Permissions**

- **Brightness:** Noctalia writes the backlight sysfs directly; your user must be in the `video` group.
- **Polkit / NetworkManager:** dinit user services live in `user-1000.userspawn`, not the logind session cgroup, so polkit cannot use locality. The shipped rule authorises `wheel`/`sudo` by group.
- **Keyring:** if the `login` keyring password differs from the account password, PAM cannot unlock it and a prompt appears every login.

## Troubleshooting

```sh
tail -f "$XDG_RUNTIME_DIR/cosmalia-session.log"   # launcher and compositor log
dinitctl --user catlog noctalia                   # shell log
dinitctl --user catlog cosmic-settings-daemon     # settings daemon log
```

| Issue | Check |
|-------|-------|
| Noctalia does not start | `dinitctl --user catlog noctalia`, session log, `ss -xlp \| grep wayland` |
| Brightness unavailable | `id` (needs `video`), backlight file permissions, `udevadm trigger --subsystem-match=backlight --action=add` |
| Cannot switch Wi-Fi | `id` (needs `wheel`), polkit rule |
| Portals not starting | `XDG_CURRENT_DESKTOP=cosmalia:COSMIC /usr/lib/xdg-desktop-portal -v -r` |
| No screen capture in OBS | `xdg-desktop-portal-wlr` installed, `ScreenCast=wlr` in `cosmalia-portals.conf` |
| Capture picker cancelled | Change `output_name` in the portal-wlr config for your display (`wayland-info`) |
| Wrong or missing file dialogs | `xdg-desktop-portal-cosmic` and `xdg-desktop-portal-gtk` installed; user config in `~/.config/xdg-desktop-portal/` overrides the shipped one |
| Black screen on live ISO hardware | Read `/run/user/1000/cosmalia-session.log` or `SESSIONLOG.TXT` on the USB partition and the last `cosmalia:` console marker |

**FAQ**

- **Hybrid tiling?** Yes, `SUPER + Y`.
- **Upstream `cosmic-comp`?** Works but lacks the fork's traffic-light decorations, blur, animations, 3-finger swipes and in-process Alt+Tab.
- **Cosmic Settings or Noctalia settings?** Both: compositor and shortcuts in Cosmic Settings; bar, dock, launcher, notifications, lock and idle in Noctalia settings.

## Building from source

- **Session package:** `makepkg -fi` (see `PKGBUILD` for version overrides and CI flags).
- **Live ISO:** `cd iso && ./build.sh` (pulls the Cosmalia packages from the signed `[cosmalia]` repository). Host requirements, environment overrides, test scripts and layout are in [`iso/README.md`](iso/README.md).

## Reverting

```sh
sudo pacman -R cosmalia-session-dinit
```

For a manual install, remove the files listed under [Installed files](#installed-files). Removing the package does not restore greeter configuration.

## Support and releases

- **Source, releases and release notes:** https://github.com/grigio/cosmalia-session-dinit/releases
- **Bug reports and support:** https://github.com/grigio/cosmalia-session-dinit/issues
- **Extended documentation:** [`iso/README.md`](iso/README.md)

## License

MIT. See [LICENSE](LICENSE).
