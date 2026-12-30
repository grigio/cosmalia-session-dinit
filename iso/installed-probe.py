#!/usr/bin/env python3
"""Verify the system installed by Calamares boots from disk with dinit.

QGA is preferred, but the installed system deliberately removes qemu-guest-agent
(live-only).  In that case the checks run through the serial console
(serial-getty-ttyS0 is enabled).  The screenshot and the report are always written.
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from probe_util import (Checks, Report, SerialShell, INSTALLED_USER_SHELL,
                        TEST_USER, TEST_PASSWORD, capture_screenshot,
                        contains, any_of)
from qga import Qga
from vmctl import Hmp

RESULT = sys.argv[1]
QGA = os.path.join(RESULT, "installed-qga.sock")
MONITOR = os.path.join(RESULT, "installed-monitor.sock")
SERIAL = os.path.join(RESULT, "installed-serial.sock")
# The installed image has no qemu-ga, so do not stall for minutes waiting for
# one: the serial getty is the expected transport.
QGA_WAIT = 45


def wait_for_qga():
    deadline = time.time() + QGA_WAIT
    while time.time() < deadline:
        try:
            q = Qga(sock=QGA)
            if q.run("echo READY", timeout=5).strip() == "READY":
                return q
        except Exception:
            pass
        time.sleep(2)
    return None


def main():
    report = Report(os.path.join(RESULT, "installed-report.txt"))
    checks = Checks(report)
    shell = None
    try:
        # Take the screenshot first: even a failed guest-agent/serial login
        # must leave evidence of what was on the framebuffer.
        try:
            hmp = Hmp(MONITOR)
        except Exception as exc:
            hmp = None
            checks.check("QEMU monitor connection", f"ERROR: {exc}", lambda _: False)
        if hmp is not None:
            capture_screenshot(checks, hmp, RESULT, "installed-desktop.ppm",
                               "installed desktop screenshot")

        qga = wait_for_qga()
        if qga is not None:
            report.say("=== QEMU Guest Agent ready ===")
            run = qga.run
            transport = "QEMU Guest Agent"
        else:
            report.say("=== QEMU Guest Agent unavailable; using serial console ===")
            shell = SerialShell(SERIAL)
            # users.conf sets setRootPassword + doReusePassword, so root takes
            # the same password as the account Calamares created. Log in as
            # root first: the actual username is discovered dynamically below
            # (the UI automation can produce a different one than TEST_USER).
            candidates = [
                ("root", TEST_PASSWORD),
                (TEST_USER, TEST_PASSWORD),
            ]
            if not shell.login(candidates, timeout=240):
                checks.check("serial console login",
                             "FAILED (no shell on ttyS0): " +
                             shell.banner[-400:].replace("\n", " | "),
                             lambda _: False)
                return
            checks.check("serial console login", f"logged in as {shell.user}",
                         contains(shell.user))
            run = shell.run
            transport = f"serial console ({shell.user})"

        report.say(f"=== in-guest checks via {transport} ===")
        # The session's user dinit manager and compositor need a few seconds
        # after the transport becomes available; sample the steady state.
        time.sleep(25)

        # (label, command, validator).  None means "non-empty, no transport
        # error"; info-only output is listed separately below.
        checks_list = [
            ("booted from disk",
             "findmnt -n -o SOURCE /; grep -o 'root=UUID=[^ ]*' /proc/cmdline",
             lambda out: "root=UUID=" in out
             and "overlay" not in out and "airootfs" not in out),
            ("pid 1", "cat /proc/1/comm", "dinit"),
            ("os release", "grep -E '^(NAME|PRETTY_NAME|ID)=' /etc/os-release",
             any_of("Artix", "Cosmalia")),
            ("fstab", "grep -v '^#' /etc/fstab | grep -v '^$' | head -8", None),
            ("boot files on ESP",
             "for d in /boot/efi /boot; do "
             "if [ -f \"$d/vmlinuz-linux\" ]; then "
             "ls -lh \"$d\"/vmlinuz-linux \"$d\"/initramfs-linux*.img 2>&1; "
             "break; fi; done",
             contains("vmlinuz-linux", "initramfs-linux")),
            ("limine config",
             "cat /boot/efi/limine.conf 2>/dev/null || cat /boot/limine.conf 2>/dev/null",
             contains("/Cosmalia", "root=UUID=", "boot():/vmlinuz-linux")),
            ("greetd",
             "dinitctl status greetd 2>&1 | head -3; cat /etc/greetd/config.toml",
             contains("cosmalia-session", "tuigreet")),
            ("dinit services", "dinitctl list 2>&1 | grep -E 'greetd|serial-getty-ttyS0' || echo MISSING",
             contains("greetd", "serial-getty-ttyS0")),
            ("users (liveuser must be gone)",
             f"u={INSTALLED_USER_SHELL}; echo INSTALLED_USER=$u; "
             "getent passwd | grep -E '^(root|greeter|test|liveuser)' | "
             "cut -d: -f1,3,6; id liveuser 2>&1 || echo LIVEUSER_GONE",
             lambda out: "LIVEUSER_GONE" in out and "liveuser:" not in out
             and any(line.startswith("INSTALLED_USER=")
                     and line != "INSTALLED_USER=" for line in out.splitlines())),
            ("live sudoers removed",
             "ls /etc/sudoers.d/99-liveuser 2>&1 || echo REMOVED", "REMOVED"),
            ("wheel sudo rule",
             "cat /etc/sudoers.d/99-cosmalia-wheel 2>&1; "
             f"u={INSTALLED_USER_SHELL}; "
             "id -nG \"$u\" | tr ' ' '\\n' | grep -x wheel || echo NOT_IN_WHEEL",
             lambda out: "NOT_IN_WHEEL" not in out and "%wheel" in out),
            ("zram (zramen)",
             "cat /proc/swaps; zramctl 2>&1 || true; "
             "dinitctl status zramen 2>&1 | head -3; "
             "ls -l /etc/dinit.d/boot.d/zramen; "
             "grep -vE '^(#|$)' /etc/dinit.d/config/zramen.conf",
             contains("/dev/zram", "zramen")),
            ("initramfs config",
             "grep HOOKS /etc/mkinitcpio.conf; ls -lh /boot/initramfs-linux*.img; "
             "cat /etc/mkinitcpio.conf.d/cosmalia-live.conf 2>/dev/null "
             "|| echo LIVE_HOOKS_REMOVED",
             contains("HOOKS=", "initramfs-linux.img", "LIVE_HOOKS_REMOVED")),
            ("desktop processes",
             "pgrep -a 'cosmic-comp|noctalia|dinit|greetd|tuigreet' | head -10 || true",
             contains("cosmic-comp", "noctalia")),
            ("user dinit services",
             f"u={INSTALLED_USER_SHELL}; echo USER=$u; "
             "sudo -u \"$u\" env XDG_RUNTIME_DIR=/run/user/$(id -u \"$u\") "
             "dinitctl --user list 2>&1 | "
             "grep -E 'noctalia|pipewire|dbus|wireplumber' || echo MISSING",
             contains("noctalia", "pipewire", "dbus")),
            ("user dinit units started",
             f"u={INSTALLED_USER_SHELL}; "
             "for s in noctalia pipewire dbus; do "
             "sudo -u \"$u\" env XDG_RUNTIME_DIR=/run/user/$(id -u \"$u\") "
             "dinitctl --user is-started \"$s\" >/dev/null 2>&1 "
             "&& echo \"$s=STARTED\" || echo \"$s=NOT_STARTED\"; done",
             contains("noctalia=STARTED", "pipewire=STARTED", "dbus=STARTED")),
            ("audio services (pipewire)",
             f"u={INSTALLED_USER_SHELL}; "
             "sudo -u \"$u\" env XDG_RUNTIME_DIR=/run/user/$(id -u \"$u\") "
             "dinitctl --user list 2>&1 | "
             "grep -E 'dbus|pipewire|wireplumber|cosmic-settings-daemon' "
             "|| echo MISSING",
             contains("pipewire", "wireplumber")),
            ("pulseaudio via pipewire",
             f"u={INSTALLED_USER_SHELL}; "
             "sudo -u \"$u\" env XDG_RUNTIME_DIR=/run/user/$(id -u \"$u\") "
             "pactl info 2>&1 | head -8 || echo MISSING",
             contains("Server String")),
            ("XDG user dirs",
             f"u={INSTALLED_USER_SHELL}; "
             "cat /home/$u/.config/user-dirs.dirs 2>&1 || echo MISSING; "
             "ls -d /home/$u/Desktop /home/$u/Downloads /home/$u/Pictures 2>&1 || true",
             lambda out: "XDG_DESKTOP_DIR" in out and "No such file" not in out),
            ("packages",
             "pacman -Q cosmalia-session-dinit cosmic-comp-traffic "
             "tinyasr-blood wtype noctalia greetd limine calamares "
             "cosmic-files zramen zramen-dinit xdg-user-dirs 2>/dev/null",
             contains("cosmalia-session-dinit", "cosmic-comp-traffic",
                      "tinyasr-blood", "wtype", "noctalia", "greetd",
                      "limine", "calamares", "cosmic-files", "zramen",
                      "zramen-dinit", "xdg-user-dirs")),
            ("cosmalia repo configured",
             "grep -A3 '^\\[cosmalia\\]' /etc/pacman.conf; "
             "test -f /etc/pacman.d/cosmalia-repo.gpg && echo KEYFILE_OK; "
             "pacman-key --list-keys "
             "2CA9C0157338039326B8EBA5F346B6CF0A04CDCF 2>&1 | head -6",
             lambda out: "[cosmalia]" in out
             and "https://grigio.github.io/cosmalia-repo/x86_64" in out
             and "KEYFILE_OK" in out
             and "2CA9C0157338039326B8EBA5F346B6CF0A04CDCF" in out),
            ("qemu-guest-agent removed",
             "pacman -Qq qemu-guest-agent qemu-guest-agent-dinit "
             "2>/dev/null || true; "
             "for f in /usr/bin/qemu-ga /etc/dinit.d/qemu-ga "
             "/etc/dinit.d/boot.d/qemu-ga; do "
             "test -e \"$f\" && echo \"LEFTOVER $f\"; done; "
             "echo QGA_CHECK_DONE",
             lambda out: "qemu-guest-agent" not in out
             and "LEFTOVER" not in out and "QGA_CHECK_DONE" in out),
        ]
        for label, command, expect in checks_list:
            checks.command(label, run, command, expect=expect)

        # Informational: useful in the report, too variable to assert on.
        info_list = [
            ("cmdline", "cat /proc/cmdline"),
            ("time sync (chrony)",
             "dinitctl status chronyd 2>&1 | head -3; "
             "chronyc tracking 2>&1 | head -10 || true"),
            ("cosmalia session log",
             f"u={INSTALLED_USER_SHELL}; "
             "cat /run/user/$(id -u \"$u\")/cosmalia-session.log 2>&1 "
             "| tail -12 || true"),
        ]
        for label, command in info_list:
            checks.info(label, run(command, timeout=30))
    except Exception as exc:
        checks.check("probe completed", f"ERROR: {exc}", lambda _: False)
    finally:
        if shell is not None:
            shell.close()
    checks.finish()


if __name__ == "__main__":
    main()
