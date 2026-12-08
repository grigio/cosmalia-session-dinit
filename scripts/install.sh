#!/usr/bin/env bash
# Install the Cosmalia session: copies files/ onto /, so the repo layout is
# the install layout. This does NOT make Cosmalia the greeter default.
#
#   ./scripts/install.sh             # session files only
#   ./scripts/install.sh --default   # ... and preselect it in gtkgreet
set -euo pipefail

if [[ $EUID -eq 0 ]]; then
    echo "run this as your user, not root: it uses sudo for /usr and must" >&2
    echo "reload the current user's dinit manager." >&2
    exit 1
fi

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
src="$root/files"

case ${1:-} in
    ''|--default) ;;
    -h|--help)
        sed -n '2,6p' "$0"
        exit 0
        ;;
    *)
        echo "usage: $0 [--default]" >&2
        exit 1
        ;;
esac

# If the files are already package-managed, copying over them only makes pacman's
# file list lie. Rebuild the package instead.
if pacman -Qq cosmalia-session-dinit >/dev/null 2>&1; then
    echo "cosmalia-session-dinit is installed as a package; pacman owns these" >&2
    echo "files. Bump pkgver/pkgrel in PKGBUILD and run 'makepkg -fi' instead." >&2
    exit 1
fi

# The old name installed the launcher in /usr/local/bin; copying the new tree
# over it would leave that file behind.
if pacman -Qq cosmic-comp-traffic-session >/dev/null 2>&1; then
    echo "the old cosmic-comp-traffic-session package is installed. Replace it" >&2
    echo "with cosmalia-session-dinit (or remove it) before running this script." >&2
    exit 1
fi

# The session starts these directly, so a missing one is a broken install,
# not a warning.
missing=0
for bin in /usr/bin/cosmic-comp /usr/bin/noctalia /usr/bin/cosmic-settings-daemon; do
    if [[ ! -x $bin ]]; then
        echo "error: $bin is missing or not executable" >&2
        missing=1
    fi
done
if (( missing )); then
    exit 1
fi

# pacman -Q does not resolve "provides": the cosmic-comp-traffic fork supplies
# /usr/bin/cosmic-comp without owning the cosmic-comp package name.
if ! pacman -Qq cosmic-comp >/dev/null 2>&1 &&
   ! pacman -Qq cosmic-comp-traffic >/dev/null 2>&1; then
    echo "warning: no cosmic-comp provider package is installed" >&2
    echo "         Install cosmic-comp or cosmic-comp-traffic." >&2
fi

while IFS= read -r -d '' f; do
    rel=${f#"$src"/}
    perm=644
    case $rel in */bin/*) perm=755 ;; esac
    printf 'install -m%s %s\n' "$perm" "/$rel"
    sudo install -D -o root -g root -m "$perm" "$f" "/$rel"
done < <(find "$src" -type f -print0 | sort -z)

# The package installs the same helper and docs; keep the source install in
# sync so "sudo cosmalia-session-default" works after the checkout is gone.
sudo install -D -o root -g root -m 755 "$root/scripts/set-default-greetd.sh" \
    /usr/bin/cosmalia-session-default
sudo install -D -o root -g root -m 644 "$root/README.md" \
    /usr/share/doc/cosmalia-session-dinit/README.md
sudo install -D -o root -g root -m 644 "$root/LICENSE" \
    /usr/share/licenses/cosmalia-session-dinit/LICENSE

# The backlight rule has to be applied to the device that is already there;
# otherwise brightness control stays unavailable until the next boot.
if command -v udevadm >/dev/null 2>&1; then
    sudo udevadm control --reload-rules
    sudo udevadm trigger --subsystem-match=backlight --action=add
    echo "reloaded udev rules for backlight devices"
fi

# Reload dinit user manager if running; otherwise it will pick up changes on next login
if dinitctl --user list >/dev/null 2>&1; then
    for svc in cosmalia-session.target noctalia cosmic-settings-daemon; do
        dinitctl --user reload "$svc" 2>/dev/null || true
    done
    echo "reloaded the dinit user service definitions"
else
    echo "note: dinit user instance not running; changes will take effect on next login"
fi
echo

echo "Cosmalia is installed but was NOT made the greeter default."
echo "Greeters that read /usr/share/wayland-sessions list it already; gtkgreet"
echo "users can run: sudo cosmalia-session-default --list"
echo "That makes it selectable without changing the default."
echo "To make it the default: sudo cosmalia-session-default"

if [[ ${1:-} == --default ]]; then
    sudo /usr/bin/cosmalia-session-default
fi