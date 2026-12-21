# Cosmalia live ISO (Artix Linux / dinit)

Self-contained build project, living in the checkout at `iso/`. It builds the
package from `SESSION_SRC_DIR`, which defaults to the repository containing
this script. Build scratch (`local-repo/`, mkarchiso work dir) defaults to
`/tmp/opencode/...` and stays outside the checkout, but the finished ISO goes
to the **project's `iso/out/`** (gitignored, and chowned back to the invoking
user). `build.sh` refuses to put packages or scratch inside `SRC_DIR` or at
unsafe paths such as `/`, `$HOME` or `/tmp` itself.

A minimal **Artix Linux** live ISO that boots with **dinit** (no systemd) and
drops straight into the Cosmalia desktop (`cosmic-comp` + Noctalia). The login
manager is **greetd with tuigreet**, a textual TUI greeter on the VT — no cage,
no GTK greeter. `initial_session` autologins `liveuser` into Cosmalia; logging
out returns to tuigreet.

This is the dinit counterpart of [`cosmalia-session/iso`](https://github.com/grigio/cosmalia-session/tree/master/iso),
which is based on CachyOS + systemd + gtkgreet.

## What is in it

- Artix `system` / `world` / `galaxy` repos only, plus local `[cosmalia]`. No
  Arch repositories or packages; `mkarchiso` is vendored in `iso/tools/`.
- Mainline Artix `linux` kernel, vendored Artix live initramfs hooks, Intel/AMD
  microcode, **Limine for both UEFI and BIOS** (normal + `copytoram=y` entries).
- `dinit`, `userspawn-dinit` (per-user dinit manager), `elogind-dinit`,
  `dbus-dinit` + `dbus-dinit-user`, `greetd` + `greetd-dinit` + `greetd-tuigreet`.
- `cosmalia-session-dinit` built from this checkout and `cosmic-comp-traffic`
  from the pinned `epoch-1.12.0` release, both served from a local pacman
  repository; `noctalia`, portals, pipewire, polkit, NetworkManager, Alacritty,
  `cosmic-files` and Octopi come from the repos. Older compositor builds declared
  `systemd-libs`; `build.sh` keeps a compatibility rewrite to `libelogind` at
  build time (a no-op for the pinned release, see below).
- **Browser:** `ungoogled-chromium` from Artix galaxy (fallback `firefox`).
  The chosen package is written into `packages.x86_64` and pinned in the
  Noctalia dock. Override with `COSMALIA_BROWSER=<pkg>`. `cosmic-screenshot`
  and `fastfetch` (both from galaxy) ship for screenshots and system info.
- Live-only D-Bus stubs for the Secret Service and COSMIC portal backend are
  saved as `*.service.cosmalia-original` before being replaced with no-ops;
  `cosmalia-postinstall` restores the real files on the installed system.
- Trimmed: no docs/man/locale via `NoExtract`, zstd squashfs level 3, no
  KDE/GNOME, buggy cosmic portal + keyring prompter disabled with D-Bus
  `/usr/bin/true` stubs. Screenshots use grim|satty + the wlr portal.
- XDG: the launcher resolves and publishes the base directories to both D-Bus
  and the dinit user manager (services/portals do not inherit its shell), and
  `xdg-user-dirs` + a skel `~/.config/user-dirs.dirs` give the live and
  installed users working `Desktop`/`Downloads`/`Pictures` paths from the
  first login. `qemu-probe.py` checks both in the session process environment.
- **Time sync:** Artix has no `systemd-timesyncd`; `chrony` + `chrony-dinit`
  are installed and `chronyd` is enabled in `boot.d` in both the live image
  and the installed system. Since those packages have no pacman install
  hook, `customize_airootfs.sh` creates the `chrony` sysuser and
  `/var/lib/chrony` explicitly.
- **zram swap:** the official Artix `galaxy` packages `zramen` and
  `zramen-dinit` provide `/usr/bin/zramen` and `/etc/dinit.d/zramen`.
  `customize_airootfs.sh` enables the service in `boot.d`, appends Cosmalia
  defaults to `/etc/dinit.d/config/zramen.conf` (compressed swap, capped at
  8 GiB, quiet at boot) and drops `/etc/sysctl.d/99-cosmalia-zramen.conf`.
  `cosmalia-postinstall` re-asserts the service symlink on disk, so both the
  live session and the installed system swap to zram. Check with
  `cat /proc/swaps` / `dinitctl status zramen`.
- **Installer:** Artix `calamares` 3.4.2 in offline mode copies the running
  squashfs to disk; Limine is deployed by a small chroot script because
  upstream Calamares does not support it (and dinit has no
  `services-systemd` module). See below.

## Build

Host packages: `mkinitcpio`, `squashfs-tools`, `limine`, `dosfstools`, `mtools`,
`libisoburn`, `base-devel` (`makepkg`, `repo-add`). `mkarchiso` is vendored, so
neither the `archiso` nor the `grub`/`syslinux` packages are needed. `limine`
supplies the BIOS/UEFI El Torito images for the ISO and the `limine bios-install`
command that build.sh runs on the finished image.

```sh
cd ~/Code/cosmalia-session-dinit/iso
SESSION_SRC_DIR=~/Code/cosmalia-session-dinit ./build.sh
```

Outputs:

- `~/Code/cosmalia-session-dinit/iso/out/cosmalia-artix-dinit-<version>-x86_64.iso`
  — lives **in the project** and is gitignored (`/iso/out/`). mkarchiso writes
  it as root; `build.sh` chowns it back to you.
- `<ISO_REPO_DIR>` — local pacman repository with `cosmalia-session-dinit`
  (default `/tmp/opencode/cosmalia-session-dinit-iso/local-repo`)
- `iso/pkg-cache/` — gitignored pacman cache, reused across rebuilds and
  chowned back to the invoking user. `build.sh` also reuses the repacked
  `cosmic-comp-traffic` package from the local repo while its source hash is
  unchanged.

Nothing is installed on the host: only `mkarchiso` runs via `sudo`. `build.sh`
works on a copy of `profile/` in `ISO_WORK_DIR` and wipes it first (mkarchiso's
`_run_once` markers otherwise reuse stale artifacts). Environment overrides:
`ISO_REPO_DIR`, `ISO_OUT_DIR`, `ISO_WORK_DIR`, `ISO_PKG_CACHE`, `COSMALIA_BROWSER`.
The work dir must have several GiB free; if `/tmp` is a small tmpfs, use a disk
path, e.g. `ISO_WORK_DIR=~/iso-build/work ISO_REPO_DIR=~/iso-build/local-repo`.
`build.sh` injects a build-only `CacheDir` pointing at `iso/pkg-cache` so pacman
never reuses stale packages from the host cache. The cache survives the work-dir
wipe, which is what makes rebuilds fast; set `ISO_PKG_CACHE` to move it
elsewhere. CI pins `COSMALIA_BROWSER=ungoogled-chromium` to skip the browser
probe's extra database sync.

The **build-time** pacman.conf uses `SigLevel = Never` and a single mirror per
repo: the build host may not trust (or has an outdated copy of) the Artix
signing keys, and mixing mirrors can pair a package with the wrong `.sig`.
Downloads still come from HTTPS official mirrors. The **live image** keeps
`SigLevel = Required DatabaseOptional` and
`customize_airootfs.sh` initialises and populates the Artix keyring inside the
chroot, so `pacman -Syu` verifies signatures normally.

A build host with a newer libalpm writes `%INSTALLED_DB%` into every local
package database record; the Artix pacman in the image warns on every call.
`customize_airootfs.sh` strips that key from `/var/lib/pacman/local/*/desc`.

`cosmic-comp-traffic` is downloaded from the pinned release (`epoch-1.12.0`)
into `packages/`; `build.sh` discovers the newest published asset dynamically
because older builds are pruned from the release (override with
`COSMIC_COMP_PKG` or `COSMIC_COMP_TAG`). Set `COSMIC_COMP_SHA256` — or drop a
`<asset>.sha256` sidecar next to a local package — to verify the download
against a published checksum. `build.sh` also rewrites any `.PKGINFO`
dependency `systemd-libs` to `libelogind`: Artix has no `systemd-libs`, and the
compositor has no direct `libsystemd` need — its `libseat` is linked against
`libelogind` on Artix. The pinned release does not declare `systemd-libs`, so
this is currently a no-op.

The pinned compositor build links against `libdisplay-info.so.4`
(libdisplay-info 0.4.0), while Artix's repositories still ship the 0.3.0
soname. `build.sh` therefore builds the official 0.4.0 release from
`libdisplay-info/PKGBUILD` (needs `meson`, `ninja` and `hwdata`) into the
local `[cosmalia]` repository. Without it `cosmic-comp` exits immediately
with "libdisplay-info.so.4: cannot open shared object file", the autologin
session ends, and greetd falls back to the tuigreet login prompt. When Artix
ships 0.4.0 or newer, pacman prefers the official package automatically.

## Bootloader: Limine everywhere

**Live ISO.** The vendored `mkarchiso` adds two boot modes, `bios.limine` and
`uefi.limine`, because upstream archiso only knows GRUB, syslinux and
systemd-boot. `profile/limine/limine.conf` is rendered into
`boot/limine/limine.conf` on the ISO with `%INSTALL_DIR%`, `%ARCH%` and
`%ARCHISO_LABEL%` substituted. The kernel and initramfs are read from the ISO
9660 volume with `boot():/...` paths, so the same menu works whether the
firmware launched `BOOTX64.EFI` from the El Torito EFI partition or the BIOS
stage from `limine-bios-cd.bin`. `build.sh` finishes the BIOS image with
`limine bios-install <iso>` (stage 1 in the ISO system area) and verifies that
both menu entries and all Limine files are present. No GRUB or syslinux files
are shipped any more.

**Installed system.** Calamares has no upstream Limine module (and Limine 12
dropped `limine-install`), so `shellprocess@limine` runs
`cosmalia-limine-install` inside the target chroot. It copies `BOOTX64.EFI` to
`\EFI\BOOT\BOOTX64.EFI`, `limine-bios.sys` and the kernel/initramfs to the ESP,
writes `limine.conf` with `root=UUID=…` from the generated fstab, registers an
NVRAM entry with `efibootmgr` (best effort), and runs `limine bios-install` for
legacy boots. On a GPT disk a BIOS boot partition (type
`21686148-6449-6E6F-744E-656564454649`) must exist: the script detects it and
passes its number to `limine bios-install`; without one, the UEFI install still
works but the BIOS install is skipped with a warning.

## Test in QEMU

```sh
./test.sh
```

Boots with KVM, OVMF (UEFI), QXL graphics and a serial console. `qemu-probe.py`
logs in on `ttyS0`, runs dinit/pacman/network checks inside the guest, captures
desktop / tuigreet / re-login screenshots, and writes `test-results/report.txt`.
`./test-bios.sh` does the same with **SeaBIOS instead of OVMF** to check the
Limine BIOS stage; its evidence goes to `test-results/bios/`. Both tests find
the newest ISO in the project's `iso/out/` (or their own `out/` from older
builds). For an interactive window with host internet via a TAP + dnsmasq +
nftables masquerade, use `./run.sh`.

## Install to disk (Calamares + Limine)

The live ISO ships an **offline** Calamares installer: `unpackfs` copies
`/run/artix/bootmnt/cosmalia/x86_64/airootfs.sfs` to the target disk (the
Artix mkarchiso mount point), so the installed system is
exactly the environment you booted (no downloads, no pacstrap, no package
chooser). Launch **Install Cosmalia** from the app menu, or run
`cosmalia-installer` in a live shell. The wizard is welcome → locale →
keyboard → partition (erase disk: 300 MiB ESP + ext4 root) → users → summary.

Two Artix-specific details differ from the CachyOS/systemd reference:

- Artix Calamares has no `bootloader` support for Limine and no
  `services-systemd` module. `/etc/calamares/settings.conf` therefore runs two
  `shellprocess` instances **inside the target chroot**:
  - `cosmalia-postinstall` drops live-only overrides (including the archiso
    mkinitcpio drop-in), generates `/etc/machine-id` (the upstream `machineid`
    module is omitted because it calls `systemd-machine-id-setup`), builds a
    normal initramfs for `/boot/vmlinuz-linux`, enables dinit services
    (`dbus`, `logind`, `NetworkManager`, `greetd`, serial getty, `chronyd`,
    `zramen`) and removes the live-only `qemu-guest-agent` packages plus the
    `qemu-ga` symlink copied with the squashfs,
    deletes `liveuser`, removes any empty `~/.config/dinit.d/boot` left by
    Calamares' skel copy, and rewrites greetd autologin for the new user.
  - The image also ships a real `~/.config/dinit.d/boot` in skel and a patched
    `/etc/xdg/userspawn/userspawnrc` that force-installs it at login. Without
    this the user `boot` service is empty and **no** boot.d units start:
    session dbus, pipewire, pipewire-pulse, wireplumber, audio and
    `cosmic-settings-daemon` all fail.
  - `cosmalia-limine-install` copies `BOOTX64.EFI` to the ESP fallback path,
    `limine-bios.sys` plus kernel + initramfs to the ESP root, and writes
    `limine.conf` with `root=UUID=…` from the generated fstab. BIOS installs
    call `limine bios-install` (using a BIOS boot partition on GPT disks);
    UEFI installs also try `efibootmgr`.
- No Boost ABI shim is needed: the Artix `calamares` package matches the
  `boost-libs` in the same repository.

### VM verification

```sh
./test-installer-full.sh            # fresh disk -> drive Calamares -> boot installed system
```

`test-installer.sh` is only the first stage: it stops its VM when it exits, so
`installer-drive.py` needs a VM kept alive by `run-installer-vm.sh` (which is
what the full script does). `./test-installed.sh` can boot the resulting disk
on its own. The installed image intentionally removes qemu-guest-agent (it is
live-only), so `installed-probe.py` falls back to the serial console. It logs in as `root`
with the password set by `installer-drive.py` (or as that account if QGA is
unavailable and the user is known), then discovers the installed non-system
user dynamically and runs the same checks; QGA is used when available. All
probes now fail the test run with a non-zero exit status when an assertion
fails. The disk can still be mounted directly to inspect files such as
`~/.config/user-dirs.dirs`.

Evidence lands in `test-results/installer/`: `installer-report.txt`,
`installer-welcome.png`, `final-installed-page.png`, `installed-report.txt`,
`installed-desktop.png` and `disk.qcow2`. For an interactive session use
`INSTALLER_ISO=/path/to/release.iso ./test-installer-full.sh` tests a specific
image instead of the newest local build. `./run-installer-vm.sh`
(VNC `127.0.0.1:5909`), then `./run-installed-vm.sh`
(VNC `127.0.0.1:5910`); both leave the monitor/QMP/QGA sockets available for
`qga.py`, `vmctl.py` and `installer-drive.py`.

## Real hardware (AMD/Intel): black screen after the boot loader

QEMU uses QXL, whose DRM driver is present immediately and needs no firmware.
On a physical machine the compositor starts while `i915`/`xe`/`amdgpu` are
still being loaded by udev, and the kernel's built-in `simpledrm` owns the EFI
framebuffer as `/dev/dri/card0`. cosmic-comp then draws to that card, which is
not connected to the panel — the result is a black screen even though dinit,
greetd and Noctalia are all running. Fixes shipped in this image:

- `cosmalia-session` waits for a DRM card with a real driver, then exports
  `COSMIC_DRM_BLOCK_DEVICES` for every `simpledrm` card still present. It uses
  both the `cardN` name and the `major:minor` from `/sys/class/drm/cardN/dev` —
  cosmic-comp resolves the blocklist against render nodes, so a bare `cardN`
  can silently fail to match. It retries the compositor if the driver is late.
- The initramfs hook overrides archiso's root overlay mount with
  `uuid=off,xino=off,index=off,metacopy=off`. Kernel 7.x enables those overlayfs
  features by default; on real hardware the boot stalled right after the
  `overlayfs: "xino" feature enabled` message. A live RAM overlay needs none
  of them.
- `mesa` (i915/xe/radeonsi DRI drivers) and `pciutils` (for `lspci -nnk`) are
  installed explicitly; on QEMU only Mesa's software rasteriser was needed.
- A udev rule gives the `video` group access to `/dev/dri/*` as a fallback for
  the brief window before elogind registers an active seat.
- The Limine menu forces text mode (`graphics: no`) and the kernel keeps
  `console=tty0`, matching the working CachyOS/systemd ISO — on real hardware
  a graphical handoff left the VT console blank. The custom initramfs
  hook `cosmalia_bootlog` records each boot stage in `BOOTLOG.TXT` on the USB's
  `ARCHISO_EFI` FAT partition; the launcher copies its log there as
  `SESSIONLOG.TXT` when Noctalia starts or DRM fails.

### Stall right after `squashfs: version 4.0`

That kernel line is printed when the squashfs module loads — immediately
before the initramfs mounts `/dev/loopN` on `/run/artix/sfs/airootfs` and
assembles the root overlay. To make the failure attributable, `cosmalia_bootlog`
now wraps both calls and prints `cosmalia: mount: start …` /
`cosmalia: mount: … returned …` and `cosmalia: overlay: …` to the console as
well as to `BOOTLOG.TXT`. A `cosmalia: root ready: …` marker from
`run_latehook()` means the root was mounted and `switch_root` is about to
execute dinit. `build.sh` also verifies `/sbin/init` → `dinit-init` and the
presence of the `cosmalia-session-dinit` user units in the live root.

If the console stops at a `mount: start dev=/dev/loopN …` marker, the stick is
stalling on a USB read. Boot the **copy squashfs to RAM** entry: it sets
`copytoram=y` so the image is read once into tmpfs and all later mounts come
from RAM. If it stops at the `overlay:` marker instead, the overlayfs options
in the hook are the place to look. Either way the log now says which one.

The Limine menu has two entries (both boot dinit and cosmalia-session-dinit):

1. **Cosmalia Live (Artix dinit)** — normal boot: `copytoram=n`,
   `console=tty0` only. A registered serial console can hang bare-metal boots
   with no working COM1; the serial getty still runs for QEMU access.
2. **Cosmalia Live (safe, copy squashfs to RAM)** — `copytoram=y`,
   `loglevel=7`; use this if the normal entry stalls reading the USB stick
   (needs ~1.5 GB RAM).

DRM diagnostics (card list + drivers, GPU modules, `lspci -nnk`, filtered
`dmesg`, sessions) go to `/run/user/1000/cosmalia-session.log`. The launcher
waits for a real GPU with `udevadm settle` (instead of a 20 s sysfs poll) and
for the compositor's Wayland socket with `inotifywait`, falling back to the old
polling loops if either tool is missing.

## dinit notes specific to this image

- `boot` → `system` → `login.target` are provided by `dinit-rc`. Services are
  **enabled with symlinks in `/etc/dinit.d/boot.d/`**; `customize_airootfs.sh`
  enables `dbus`, `NetworkManager`, `greetd` and `zramen` there. `zramen`
  waits for `pre-local.target`, so dinit-rc's `sysctl` service has already
  applied `/etc/sysctl.d/99-cosmalia-zramen.conf` when zram is created.
- `greetd` has `depends-on = login.target` and `options = runs-on-console`.
  The default `getty` on `tty1` is removed (`/usr/lib/dinit.d/boot.d/agetty`)
  to avoid fighting greetd for the VT; a standalone `serial-getty-ttyS0` is
  enabled instead for serial access. No `@` in the name: dinit treats it as a
  template/instance separator and refuses to load such a service file.
- The user D-Bus bus comes from `dbus-dinit-user`
  (`/etc/dinit.d/user/dbus`), the per-user dinit manager from `userspawn`.
  `userspawnrc` copies its own `boot`/`boot.d` into `~/.config/dinit.d`, so
  the live user's skel ships `~/.config/dinit.d/boot.d/` symlinks enabling
  `dbus`, `pipewire`, `pipewire-pulse` and `wireplumber`. This is what lets
  `cosmalia-session` call `dinitctl --user` and publish the activation
  environment.
- The initramfs drop-in loads `loop` and `dm-snapshot` in `MODULES=()`. Without
  them the `archiso` hook cannot allocate a loop device for `airootfs.sfs`
  and boot drops to the initramfs rescue shell.
- `pam_securetty.so` is removed from `/etc/pam.d/greetd`: greetd has no
  `PAM_TTY`, so autologin would otherwise silently fall back to the greeter.
- `elogind` replaces `systemd-logind`; a drop-in ignores suspend/lid events.

## Layout

```
cosmalia-session-dinit/iso/   # in the git checkout; also mirrored in /tmp
├── build.sh          # builds the local package + the ISO
├── test.sh           # headless QEMU (OVMF/UEFI) verification
├── test-bios.sh      # headless QEMU (SeaBIOS) verification of Limine BIOS
├── test-installer-full.sh  # full installer + installed-disk test
├── test-installer.sh / test-installed.sh
├── run-installer-vm.sh / run-installed-vm.sh
├── installer-probe.py / installer-drive.py / installed-probe.py
├── qga.py / vmctl.py  # QEMU guest-agent / monitor helpers
├── run.sh            # interactive QEMU with host internet
├── qemu-probe.py     # serial-console + HMP probe used by test.sh
├── out/              # generated ISOs (gitignored, chowned to the builder)
├── common.sh         # shared ISO-discovery helper for the test scripts
├── tools/mkarchiso   # vendored build tool, with bios/uefi.limine
├── profile/
│   ├── profiledef.sh
│   ├── packages.x86_64
│   ├── pacman.conf                # template; @REPO_DIR@ substituted by build.sh
│   ├── mirrorlist-artix
│   ├── limine/limine.conf         # BIOS+UEFI menu (mkarchiso substitutes tokens)
│   └── airootfs/                  # copied into the image before pacstrap
```
