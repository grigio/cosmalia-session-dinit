#!/usr/bin/env bash
# Build a minimal Artix Linux (dinit) live ISO that boots straight into
# Cosmalia via greetd + tuigreet.
#
# Run as the normal user: only mkarchiso is invoked through sudo. Nothing on
# the host is installed or overwritten. The Cosmalia packages come from the
# signed public repository, and the finished ISO appears in iso/out/.
set -euo pipefail

ISO_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
# Keep the mkarchiso work dir outside the source repo, but put the finished ISO
# in the project's own (gitignored) iso/out/. Point SESSION_SRC_DIR at the repo;
# override for CI or a different checkout.
SRC_DIR="${SESSION_SRC_DIR:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)}"
[[ -d "$SRC_DIR" ]] || {
    echo "SESSION_SRC_DIR does not exist: $SRC_DIR" >&2
    exit 1
}
SOURCE_PROFILE="$ISO_DIR/profile"
COSMALIA_REPO_URL="https://grigio.github.io/cosmalia-repo/x86_64"
OUT_DIR="${ISO_OUT_DIR:-$SRC_DIR/iso/out}"
WORK_DIR="${ISO_WORK_DIR:-/tmp/opencode/cosmalia-artix-dinit-iso-work}"
# Package cache lives in the gitignored iso/pkg-cache (outside the wiped work
# dir) so rebuilds reuse already-downloaded packages. mkarchiso creates files
# there as root; build.sh hands it back to the invoking user at the end.
PKG_CACHE_DIR="${ISO_PKG_CACHE:-$ISO_DIR/pkg-cache}"
# Work on a copy: generated pacman.conf / package list never touch the source.
PROFILE="$WORK_DIR/profile"

# Guard: mkarchiso scratch must stay outside the source checkout (no root-owned
# build debris in git). Two exceptions, both gitignored and both chowned back to
# the invoking user: the finished ISO in iso/out and the reusable package cache
# in iso/pkg-cache.
SRC_REAL="$(realpath -m -- "$SRC_DIR")"
ISO_OUT_REAL="$SRC_REAL/iso/out"
OUT_REAL="$(realpath -m -- "$OUT_DIR")"
[[ -n "$WORK_DIR" ]] || { echo "Refusing an empty build path" >&2; exit 1; }
case "$(realpath -m -- "$WORK_DIR")" in
    /|/etc|/usr|/var|/boot|/home|/tmp|"$HOME"|"$SRC_REAL"|"$SRC_REAL"/*)
        echo "Refusing unsafe build scratch path: $WORK_DIR" >&2
        exit 1
        ;;
esac
case "$OUT_REAL" in
    "$ISO_OUT_REAL"|"$ISO_OUT_REAL"/*) ;;
    "$SRC_REAL"|"$SRC_REAL"/*)
        echo "Refusing to write the ISO inside the source repo outside $ISO_OUT_REAL: $OUT_DIR" >&2
        exit 1
        ;;
esac

log() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
SUDO=(); (( EUID == 0 )) || SUDO=(sudo)

for tool in pacman limine bsdtar lsinitcpio; do
    command -v "$tool" >/dev/null || { echo "$tool not found (see README.md)" >&2; exit 1; }
done
[[ -f "$SOURCE_PROFILE/airootfs/etc/pacman.d/cosmalia-repo.gpg" ]] || {
    echo "Cosmalia repository signing key missing from the ISO profile" >&2
    exit 1
}
# mkarchiso is vendored in iso/tools so the build needs no Arch repository.
# The strap tool is basestrap on Artix (artools-base) or pacstrap elsewhere.
[[ -x "$ISO_DIR/tools/mkarchiso" ]] || {
    echo "vendored mkarchiso not found: $ISO_DIR/tools/mkarchiso" >&2
    exit 1
}
command -v basestrap >/dev/null 2>&1 || command -v pacstrap >/dev/null 2>&1 || {
    echo "neither basestrap nor pacstrap found (install artools-base on Artix)" >&2
    exit 1
}

mkdir -p "$OUT_DIR"
# mkarchiso uses _run_once markers in the work dir; reuse would silently skip
# the changed profile files. This directory is build-only scratch space.
"${SUDO[@]}" rm -rf "$WORK_DIR"
mkdir -p "$WORK_DIR" "$PKG_CACHE_DIR"
cp -a "$SOURCE_PROFILE" "$PROFILE"
rm -f "$OUT_DIR"/*.iso

# ---------------------------------------------------------------------------
# 1. Pick a browser. Only Artix repos are configured: galaxy ships
#    ungoogled-chromium and firefox. Noctalia dock pins need the exact
#    desktop-entry stem, not the human-readable Name.
# ---------------------------------------------------------------------------
probe_conf="$WORK_DIR/browser-probe-pacman.conf"
probe_db="$WORK_DIR/browser-probe-db"
cp -f "$SOURCE_PROFILE/pacman.conf" "$probe_conf"
mkdir -p "$probe_db"

repo_has() {
    pacman -b "$probe_db" --config "$probe_conf" -Si "$1" >/dev/null 2>&1
}

log "Syncing configured repositories (Artix + $COSMALIA_REPO_URL)"
if ! "${SUDO[@]}" pacman -b "$probe_db" --config "$probe_conf" -Sy --noconfirm >/dev/null; then
    echo "failed to sync configured repositories for the browser probe" >&2
    exit 1
fi

BROWSER_PKG=""
BROWSER_NAME=""
if [[ -n "${COSMALIA_BROWSER:-}" ]]; then
    BROWSER_PKG="$COSMALIA_BROWSER"
    BROWSER_NAME="$BROWSER_PKG"
    [[ "$BROWSER_PKG" == ungoogled-chromium ]] && BROWSER_NAME="chromium"
    log "Browser forced by COSMALIA_BROWSER: $BROWSER_PKG (dock: $BROWSER_NAME)"
else
    for candidate in ungoogled-chromium firefox; do
        if repo_has "$candidate"; then
            BROWSER_PKG="$candidate"
            # Artix ungoogled-chromium ships chromium.desktop (Exec=chromium),
            # not ungoogled-chromium.desktop. Noctalia pins the desktop stem.
            BROWSER_NAME="$candidate"
            [[ "$candidate" == ungoogled-chromium ]] && BROWSER_NAME="chromium"
            break
        fi
    done
fi

if [[ -z "$BROWSER_PKG" ]]; then
    echo "No browser package found in the Artix repositories (tried" >&2
    echo "ungoogled-chromium, firefox). Set COSMALIA_BROWSER to override." >&2
    exit 1
fi
log "Using browser: $BROWSER_PKG (dock entry: $BROWSER_NAME)"

# ---------------------------------------------------------------------------
# 2. Generate the build pacman.conf and package list.
# ---------------------------------------------------------------------------
cp -f "$SOURCE_PROFILE/pacman.conf" "$PROFILE/pacman.conf"

# Use a build-only package cache: mkarchiso passes -c to pacstrap/basestrap,
# which would otherwise reuse the host's cache. A cache shared with another
# distro can contain stale packages that fail the database checksum.
mkdir -p "$PKG_CACHE_DIR"
sed -i "/^\[options\]/a CacheDir = $PKG_CACHE_DIR" "$PROFILE/pacman.conf"

# The live image uses Include paths, so ship the mirrorlists it references.
# The directory can be absent in a fresh checkout (git does not track empties).
mkdir -p "$PROFILE/airootfs/etc/pacman.d"
cp -f "$SOURCE_PROFILE/mirrorlist-artix" "$PROFILE/airootfs/etc/pacman.d/"

# Dock pin is the chosen browser's desktop name, not its pacman package name.
sed -i "s|@BROWSER@|$BROWSER_NAME|g" \
    "$PROFILE/airootfs/etc/skel/.local/state/noctalia/settings.toml"

printf '\n# browser chosen by build.sh: %s\n%s\n' "$BROWSER_PKG" "$BROWSER_PKG" \
    >>"$PROFILE/packages.x86_64"

log "Cosmalia packages come from $COSMALIA_REPO_URL"

# ---------------------------------------------------------------------------
# 3. Build the ISO.
# ---------------------------------------------------------------------------
log "Running mkarchiso (Limine BIOS+UEFI; work: $WORK_DIR, output: $OUT_DIR)"
"${SUDO[@]}" env "PATH=$ISO_DIR/tools:$PATH" "$ISO_DIR/tools/mkarchiso" -v -w "$WORK_DIR" -o "$OUT_DIR" "$PROFILE"

# xorriso writes the El Torito BIOS image, but the stage 1 bootstrap that makes
# the ISO (and a USB stick flashed from it) boot on legacy firmware has to be
# patched in afterwards: `limine bios-install <iso>`. mkarchiso cannot do this
# from the profile because the ISO does not exist yet. See USAGE.md in limine.
iso="$(find "$OUT_DIR" -maxdepth 1 -name '*.iso' -print -quit)"
[[ -n "$iso" ]] || { echo "mkarchiso produced no ISO in $OUT_DIR" >&2; exit 1; }
log "Installing Limine BIOS stage 1 into $(basename "$iso")"
"${SUDO[@]}" limine bios-install "$iso"

# Fail early if the bootloader files or menu did not make it onto the image.
# Both entries must be present, including the copytoram=y fallback.
boot_files="$(bsdtar -tf "$iso" 2>/dev/null || true)"
for required in boot/limine/limine.conf boot/limine/limine-bios.sys \
                boot/limine/limine-bios-cd.bin boot/limine/limine-uefi-cd.bin \
                EFI/BOOT/BOOTX64.EFI; do
    grep -qx "$required" <<<"$boot_files" || {
        echo "ISO is missing $required (Limine boot setup failed)" >&2
        exit 1
    }
done
grep -q 'copytoram=y' "$WORK_DIR/iso/boot/limine/limine.conf" || {
    echo "generated Limine menu lacks the safe copytoram=y entry" >&2
    exit 1
}
grep -q 'copytoram=y' <<<"$(bsdtar -xOf "$iso" boot/limine/limine.conf)" || {
    echo "the built ISO's Limine menu lacks the safe copytoram=y entry" >&2
    exit 1
}
if grep -Eq '(^|/)(grub|syslinux)/' <<<"$boot_files"; then
    echo "stale GRUB/syslinux files found on the Limine ISO" >&2
    exit 1
fi
log "Verified Limine BIOS/UEFI files, both menu entries, and no GRUB/syslinux files"

# Fail loudly if our initramfs hook is only copied (add_file) instead of
# registered (add_runscript): in that case run_hook() never runs and both the
# boot log and the overlay-mount override are silently absent.
initrd="$(find "$WORK_DIR/iso" -name 'initramfs-linux.img' -print -quit)"
check_dir="$(mktemp -d)"
# Run the inspection in a subshell so the scratch dir is cleaned up on both
# success and failure (set -e in the parent would skip a plain rm on failure).
if ! (
    trap 'rm -rf "$check_dir"' EXIT
    [[ -n "$initrd" ]] || { echo "no initramfs found in $WORK_DIR/iso" >&2; exit 1; }
    ( cd "$check_dir" && lsinitcpio -x "$initrd" ) >/dev/null 2>&1 ||
        { echo "Could not inspect the generated initramfs: $initrd" >&2; exit 1; }
    for hook in artix artix_loop_mnt cosmalia_bootlog; do
        grep -q "$hook" "$check_dir/config" || {
            echo "initramfs hook $hook is not registered (check its install script)" >&2
            exit 1
        }
    done
    # The boot-log hook is also the progress beacon for the reported
    # "stuck at squashfs: version 4.0" stall. Guard against a stale copy.
    grep -q 'mount: start dev=' "$check_dir/hooks/cosmalia_bootlog" || {
        echo "generated initramfs lacks the cosmalia boot-stage markers" >&2
        exit 1
    }
); then
    exit 1
fi
log "Verified Artix live hooks and cosmalia_bootlog are registered in the initramfs"

# ---------------------------------------------------------------------------
# 3b. Verify the handoff after switch_root: /sbin/init must be dinit, and the
#     launcher + user dinit units from cosmalia-session-dinit plus tinyasr-blood
#     and wtype must be present.
#     A broken /sbin/init is indistinguishable from an initramfs hang unless
#     it is checked here.
# ---------------------------------------------------------------------------
live_root="$WORK_DIR/x86_64/airootfs"
for target in sbin/init usr/bin/init; do
    resolved="$(readlink "$live_root/$target" 2>/dev/null || true)"
    [[ "$resolved" == *dinit-init ]] || {
        echo "$target must point at dinit-init, got '${resolved:-<not a symlink>}'" >&2
        exit 1
    }
done
for required in usr/bin/cosmalia-session \
                usr/bin/tinyasr-blood \
                usr/bin/wtype \
                etc/dinit.d/user/cosmalia-session.target \
                etc/dinit.d/user/noctalia \
                etc/dinit.d/user/cosmic-settings-daemon \
                etc/dinit.d/zramen \
                etc/dinit.d/boot.d/zramen \
                etc/dinit.d/config/zramen.conf \
                etc/sysctl.d/99-cosmalia-zramen.conf \
                etc/pacman.d/cosmalia-repo.gpg \
                usr/lib/libdisplay-info.so.4; do
    [[ -e "$live_root/$required" ]] || {
        echo "missing $required in the live root (cosmalia-session-dinit not installed?)" >&2
        exit 1
    }
done
grep -q '^\[cosmalia\]' "$live_root/etc/pacman.conf" || {
    echo "live /etc/pacman.conf lacks the [cosmalia] repository" >&2
    exit 1
}
grep -q '^Server *= *https://grigio.github.io/cosmalia-repo/x86_64$' \
    "$live_root/etc/pacman.conf" || {
    echo "live /etc/pacman.conf does not point [cosmalia] at the public repository" >&2
    exit 1
}
for pkg in cosmalia-session-dinit cosmic-comp-traffic tinyasr-blood; do
    compgen -G "$live_root/var/lib/pacman/local/$pkg-*" >/dev/null || {
        echo "$pkg was not installed from the [cosmalia] repository" >&2
        exit 1
    }
done
log "Verified /sbin/init -> dinit, cosmalia-session-dinit units, Cosmalia packages, and [cosmalia] repo config in the live root"

# mkarchiso runs as root, so the ISO and the package cache would otherwise be
# root-owned in the checkout. Hand both back to the invoking user (both paths
# are gitignored, see iso/.gitignore).
if (( EUID != 0 )); then
    if compgen -G "$OUT_DIR/*.iso" >/dev/null; then
        "${SUDO[@]}" chown "$(id -u):$(id -g)" "$OUT_DIR"/*.iso
    fi
    case "$(realpath -m -- "$PKG_CACHE_DIR")" in
        "$(realpath -m -- "$ISO_DIR")"/*)
            "${SUDO[@]}" chown -R "$(id -u):$(id -g)" "$PKG_CACHE_DIR"
            ;;
    esac
fi

echo
log "Finished. ISO files (in the project, gitignored):"
ls -lh "$OUT_DIR"/*.iso
