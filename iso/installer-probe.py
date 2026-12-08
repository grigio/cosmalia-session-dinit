#!/usr/bin/env python3
"""Verify the integrated Artix Calamares installer inside the live VM and start it.

Uses QEMU Guest Agent (available in the ISO) for reliable in-guest output.
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from probe_util import (Checks, Report, capture_screenshot, contains, any_of)
from qga import Qga
from vmctl import Hmp

RESULT = sys.argv[1]


def main():
    report = Report(os.path.join(RESULT, "installer-report.txt"))
    checks = Checks(report)
    hmp = None
    shot_done = False
    try:
        # Give the guest agent time to appear after boot.
        qga = None
        deadline = time.time() + 180
        while time.time() < deadline:
            try:
                candidate = Qga()
                candidate.run("echo READY", timeout=5)
                qga = candidate
                break
            except Exception:
                time.sleep(2)
        if qga is None:
            checks.check("QEMU Guest Agent ready", "NOT AVAILABLE",
                         lambda _: False)
        else:
            checks.check("QEMU Guest Agent ready", "READY", True)
            checks_list = [
                ("live OS",
                 "cat /etc/os-release | grep -E '^(NAME|PRETTY_NAME|ID)='",
                 any_of("Artix", "Cosmalia")),
                ("installer packages",
                 "pacman -Q calamares limine qt6-wayland efibootmgr dosfstools "
                 "btrfs-progs squashfs-tools rsync 2>/dev/null",
                 contains("calamares", "limine", "qt6-wayland", "efibootmgr",
                          "dosfstools", "btrfs-progs", "squashfs-tools", "rsync")),
                ("installer launcher",
                 "ls -l /usr/local/bin/cosmalia-installer "
                 "/usr/local/bin/cosmalia-postinstall "
                 "/usr/local/bin/cosmalia-limine-install 2>&1",
                 lambda out: "No such file" not in out
                 and out.count("cosmalia-") >= 3),
                ("desktop entry",
                 "grep -E '^(Name|Exec|Comment)=' "
                 "/usr/share/applications/cosmalia-installer.desktop",
                 contains("Name=", "Exec=", "Comment=")),
                ("calamares sequence",
                 "grep -E 'welcome|partition|unpackfs|shellprocess@cosmalia|"
                 "shellprocess@limine|umount' /etc/calamares/settings.conf | tail -20",
                 contains("unpackfs", "shellprocess@cosmalia",
                          "shellprocess@limine")),
                ("unpackfs source",
                 "grep -E 'source:|sourcefs:|destination:' "
                 "/etc/calamares/modules/unpackfs.conf",
                 contains("source:", "destination:")),
                ("custom configs", "ls /etc/calamares/modules/", None),
                ("branding",
                 "grep -E 'productName|bootloaderEntryName' "
                 "/usr/share/calamares/branding/cosmalia/branding.desc",
                 contains("productName", "bootloaderEntryName")),
                ("branding assets",
                 "ls -1 /usr/share/calamares/branding/cosmalia/", None),
                ("calamares binary", "calamares --version 2>&1 | head -3 || true", None),
                ("calamares libs",
                 "lib=$(ls /usr/lib/libcalamares.so.* 2>/dev/null | head -1); "
                 "echo LIB=$lib; ldd \"$lib\" 2>/dev/null "
                 "| grep 'not found' || echo ALL_LIBS_OK",
                 contains("LIB=/usr/lib/libcalamares.so.", "ALL_LIBS_OK")),
                ("limine binary", "limine --version 2>&1 | head -2 || true", None),
                ("live squashfs",
                 "ls -lh /run/artix/bootmnt/cosmalia/x86_64/airootfs.sfs 2>&1",
                 "airootfs.sfs"),
                ("target disk", "lsblk -o NAME,SIZE,TYPE /dev/vda | head -6",
                 "vda"),
            ]
            for label, command, expect in checks_list:
                checks.command(label, qga.run, command, expect=expect)

            report.say("=== launching Calamares in the live Wayland session ===")
            # The Noctalia bar covers the bottom-right navigation buttons in a
            # 1024x768 framebuffer; move it to the top and hide the dock for
            # the automated run (this only changes the live user's settings).
            launch = qga.run(
                'f=/home/liveuser/.local/state/noctalia/settings.toml; '
                'awk \'/^\\[dock\\]/{d=1} d&&/^enabled = true/{sub(/true/,"false");d=0} '
                '{print}\' "$f" > "$f.tmp" && mv "$f.tmp" "$f" && chown liveuser:liveuser "$f"; '
                'awk \'/^\\[bar.default\\]/{b=1} b&&/^position = "bottom"/{sub(/bottom/,"top");b=0} '
                '{print}\' "$f" > "$f.tmp" && mv "$f.tmp" "$f" && chown liveuser:liveuser "$f"; '
                'rm -f /tmp/kdsingleapp-* /tmp/calamares-root-*; '
                'wl=$(basename "$(ls /run/user/1000/wayland-* 2>/dev/null | head -1)"); '
                'echo "WAYLAND=$wl"; '
                'nohup env LANG=en_US.UTF-8 LC_ALL=C.UTF-8 XDG_RUNTIME_DIR=/run/user/1000 '
                'WAYLAND_DISPLAY="$wl" QT_QPA_PLATFORM=wayland calamares -D8 '
                '>/tmp/calamares.log 2>&1 & '
                'echo "LAUNCHED=$!"; sleep 12; pgrep -a calamares || echo NOT_RUNNING',
                timeout=60)
            checks.check("calamares launched", launch,
                         lambda out: "WAYLAND=" in out and "LAUNCHED=" in out
                         and "NOT_RUNNING" not in out and "calamares" in out)
            checks.info("calamares log tail", qga.run("tail -20 /tmp/calamares.log"))
    except Exception as exc:
        checks.check("probe completed", f"ERROR: {exc}", lambda _: False)
    finally:
        # Always leave the welcome screenshot behind, even if QGA failed.
        try:
            hmp = Hmp(os.path.join(RESULT, "monitor.sock"))
        except Exception as exc:
            checks.check("QEMU monitor connection", f"ERROR: {exc}",
                         lambda _: False)
        if hmp is not None and not shot_done:
            capture_screenshot(checks, hmp, RESULT, "installer-welcome.ppm",
                               "installer screenshot")
    checks.finish()


if __name__ == "__main__":
    main()
