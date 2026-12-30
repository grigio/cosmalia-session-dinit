#!/usr/bin/env python3
"""Verify the Artix/dinit live ISO through the serial console + QEMU HMP screenshots."""
import os
import re
import shlex
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from probe_util import (Checks, Report, connect, drain, nonempty,
                        capture_screenshot, contains, any_of)

RESULT = sys.argv[1]
MONITOR = os.path.join(RESULT, "monitor.sock")
SERIAL = os.path.join(RESULT, "serial.sock")


class Hmp:
    def __init__(self, path):
        self.s = connect(path)

    def cmd(self, line, wait=0.8):
        self.s.sendall((line + "\n").encode())
        time.sleep(wait)
        out = b""
        self.s.setblocking(False)
        try:
            while True:
                d = self.s.recv(65536)
                if not d:
                    break
                out += d
        except (BlockingIOError, OSError):
            pass
        self.s.setblocking(True)
        return re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", out.decode("utf-8", "replace"))


def main():
    report = Report(os.path.join(RESULT, "report.txt"))
    checks = Checks(report)
    hmp = None
    ser = None
    desktop_shot = False
    try:
        hmp = Hmp(MONITOR)
        ser = connect(SERIAL)
        report.say("=== connected to QEMU monitor and serial console ===")

        # Wait for the serial getty, then log in as root (empty password).
        boot = ""
        deadline = time.time() + 180
        while time.time() < deadline:
            boot += drain(ser, 0.5)
            if "login:" in boot:
                break
        checks.check("serial login prompt",
                     "login: prompt reached" if "login:" in boot
                     else "NO LOGIN PROMPT", "login: prompt reached")

        # Surface the initramfs progress beacons from cosmalia_bootlog. They
        # are evidence that the squashfs/overlay mounts and switch_root to
        # dinit completed (and pinpoint the stage if a boot stalls).
        markers = [l.strip() for l in boot.replace("\r", "").split("\n")
                   if "cosmalia:" in l or "artix: mount handler" in l]
        # The Limine cmdline sets console=tty0 only, so mkinitcpio's msg()
        # markers go to the VGA console and not to ttyS0. Assert on the
        # on-disk copy from inside the guest (see "initramfs boot log" below).
        checks.info("initramfs boot markers (serial)",
                    "\n".join(markers) or "NONE (expected: console=tty0 only)")

        def login(timeout=10):
            for attempt in range(4):
                drain(ser, 0.5)
                ser.sendall(b"\r")
                time.sleep(0.5)
                ser.sendall(b"root\r")
                time.sleep(6)
                ser.sendall(b"\r")
                time.sleep(1)
                ser.sendall(b"echo __LOGIN_OK__\r")
                out = ""
                deadline = time.time() + timeout
                # the echoed command contains the marker too; require the real output
                while time.time() < deadline and out.count("__LOGIN_OK__") < 2:
                    out += drain(ser, 0.4)
                if out.count("__LOGIN_OK__") >= 2:
                    return attempt + 1
            return None

        attempt = login()
        if attempt is None:
            checks.check("serial root login", "FAILED", lambda _: False)
        else:
            checks.check("serial root login",
                         f"root shell ready on ttyS0 (attempt {attempt})", True)

            counter = [0]

            def run(command, timeout=20):
                """Run a shell command on the VM and return stdout, marker-delimited."""
                counter[0] += 1
                n = counter[0]
                begin, endmark = f"__B_{n}__", f"__E_{n}__"
                drain(ser, 0.5)  # discard pending kernel/service logs
                ser.sendall((f"echo {begin}; {command}; echo {endmark}\r").encode())
                out = ""
                deadline = time.time() + timeout
                while time.time() < deadline and out.count(endmark) < 2:
                    out += drain(ser, 0.4)
                lines = [l.strip() for l in out.replace("\r", "").split("\n") if l.strip()]
                try:
                    b = max(i for i, l in enumerate(lines) if begin in l)
                    e = max(i for i, l in enumerate(lines) if endmark in l)
                except ValueError:
                    return "NO MARKER (command timed out)"
                return "\n".join(lines[b + 1:e])

            # The browser package is chosen at build time; accept whichever
            # one is installed (or the one pinned via COSMALIA_BROWSER).
            browser = os.environ.get("COSMALIA_BROWSER", "").strip()
            if browser:
                browser_cmd = f"pacman -Q {shlex.quote(browser)} 2>&1"
                browser_expect = contains(browser)
                browser_bin = f" || command -v {shlex.quote(browser)}"
            else:
                browser_cmd = ("pacman -Q ungoogled-chromium 2>/dev/null "
                               "|| pacman -Q firefox 2>&1")
                browser_expect = any_of("ungoogled-chromium", "firefox", "chromium")
                browser_bin = ""

            checks_list = [
                ("kernel cmdline", "cat /proc/cmdline", None, 20),
                ("initramfs boot log",
                 "cat /run/cosmalia-bootlog.txt 2>&1 | tail -20",
                 any_of("cosmalia:", "mount: start dev="), 20),
                ("os release",
                 "grep -E '^(NAME|PRETTY_NAME|ID|ID_LIKE)=' /etc/os-release",
                 any_of("Artix", "Cosmalia"), 20),
                ("pid 1", "cat /proc/1/comm", "dinit", 20),
                ("system dinit services",
                 "dinitctl list 2>&1 | grep -E 'greetd|dbus|serial-getty' "
                 "| head -20 || echo MISSING",
                 contains("greetd", "dbus", "serial-getty"), 20),
                ("greetd status", "dinitctl status greetd 2>&1 || true", None, 20),
                ("greetd config", "cat /etc/greetd/config.toml",
                 contains("tuigreet", "cosmalia-session"), 20),
                ("greetd environments", "cat /etc/greetd/environments",
                 "cosmalia-session", 20),
                ("sessions", "loginctl list-sessions --no-legend 2>&1 || true",
                 lambda out: "Session" in out or "liveuser" in out, 20),
                ("session service",
                 "for s in $(loginctl list-sessions --no-legend 2>/dev/null "
                 "| awk '{print $1}'); do "
                 "loginctl show-session $s -p Service -p Type -p Name -p State; done",
                 contains("Service=", "Type="), 20),
                ("session processes",
                 "pgrep -a 'cosmic-comp|noctalia|cosmic-settings-daemon|"
                 "greetd|tuigreet' || true",
                 contains("cosmic-comp", "noctalia"), 20),
                ("wayland socket", "ls -l /run/user/1000/wayland-* 2>&1 || true",
                 lambda out: "No such file" not in out and "wayland-" in out, 20),
                ("user dinit services",
                 "sudo -u liveuser env XDG_RUNTIME_DIR=/run/user/1000 "
                 "dinitctl --user list 2>&1 | "
                 "grep -E 'noctalia|pipewire|dbus|wireplumber' || echo MISSING",
                 contains("noctalia", "pipewire", "dbus"), 25),
                ("user dinit units started",
                 "for s in noctalia pipewire dbus; do "
                 "sudo -u liveuser env XDG_RUNTIME_DIR=/run/user/1000 "
                 "dinitctl --user is-started \"$s\" >/dev/null 2>&1 "
                 "&& echo \"$s=STARTED\" || echo \"$s=NOT_STARTED\"; done",
                 contains("noctalia=STARTED", "pipewire=STARTED", "dbus=STARTED"), 25),
                ("XDG env in noctalia process",
                 "p=$(pgrep -x noctalia | head -1); "
                 "if [ -n \"$p\" ]; then tr '\\0' '\\n' </proc/$p/environ | "
                 "grep -E '^XDG_(CONFIG|DATA|CACHE|STATE)_HOME=|^XDG_(DATA|CONFIG)_DIRS=' "
                 "| sort; else echo MISSING; fi",
                 contains("XDG_CONFIG_HOME=", "XDG_DATA_HOME=", "XDG_CONFIG_DIRS="), 20),
                ("XDG user dirs",
                 "cat /home/liveuser/.config/user-dirs.dirs 2>&1 || echo MISSING; "
                 "ls -d /home/liveuser/Desktop /home/liveuser/Downloads "
                 "/home/liveuser/Pictures 2>&1 || true",
                 lambda out: "XDG_DESKTOP_DIR" in out and "No such file" not in out, 20),
                ("cosmalia log",
                 "test -f /run/user/1000/cosmalia-session.log && "
                 "cat /run/user/1000/cosmalia-session.log || echo MISSING",
                 contains("cosmalia:"), 20),
                ("packages",
                 "pacman -Q cosmalia-session-dinit cosmic-comp-traffic "
                 "tinyasr-blood wtype noctalia greetd greetd-tuigreet "
                 "alacritty cosmic-settings 2>&1",
                 contains("cosmalia-session-dinit", "cosmic-comp-traffic",
                          "tinyasr-blood", "wtype", "noctalia", "greetd",
                          "greetd-tuigreet", "alacritty",
                          "cosmic-settings"), 20),
                ("cosmalia repo configured",
                 "grep -A3 '^\\[cosmalia\\]' /etc/pacman.conf; "
                 "test -f /etc/pacman.d/cosmalia-repo.gpg && echo KEYFILE_OK; "
                 "pacman-key --list-keys "
                 "2CA9C0157338039326B8EBA5F346B6CF0A04CDCF 2>&1 | head -6",
                 lambda out: "[cosmalia]" in out
                 and "https://grigio.github.io/cosmalia-repo/x86_64" in out
                 and "KEYFILE_OK" in out
                 and "2CA9C0157338039326B8EBA5F346B6CF0A04CDCF" in out, 20),
                ("browser package", browser_cmd, browser_expect, 20),
                ("browser libs",
                 "b=$(command -v chromium || command -v ungoogled-chromium"
                 f"{browser_bin}); echo BIN=$b; "
                 "ldd \"$b\" 2>&1 | grep 'not found' || echo ALL_LIBS_OK",
                 contains("BIN=/", "ALL_LIBS_OK"), 25),
                ("noctalia settings",
                 "grep -E '^(config_version|builtin|mode|position)' "
                 "/home/liveuser/.local/state/noctalia/settings.toml",
                 "config_version", 20),
                ("syncthing extension",
                 "grep -i syncthing /home/liveuser/.local/state/noctalia/settings.toml "
                 "&& echo FOUND || echo CLEAN",
                 "CLEAN", 20),
                ("copied shortcuts",
                 "ls -1 /home/liveuser/.config/cosmic/"
                 "com.system76.CosmicSettings.Shortcuts/v1/", None, 20),
                ("wallpaper",
                 "ls -l /usr/share/backgrounds/cosmalia-wallpaper.png; "
                 "grep -A1 'wallpaper.default' "
                 "/home/liveuser/.local/state/noctalia/settings.toml",
                 lambda out: "No such file" not in out and "wallpaper.default" in out, 20),
                ("zram (zramen)",
                 "cat /proc/swaps; zramctl 2>&1 || true; "
                 "dinitctl status zramen 2>&1 | head -3; "
                 "grep -vE '^(#|$)' /etc/dinit.d/config/zramen.conf",
                 contains("/dev/zram", "zramen"), 20),
            ]
            for label, command, expect, timeout in checks_list:
                checks.command(label, run, command, expect=expect, timeout=timeout)

            for label, command in [
                ("network address", "ip -4 addr show up | grep inet || true"),
                ("network route", "ip route | head -5"),
                ("DNS", "cat /etc/resolv.conf"),
                ("internet (curl)",
                 "curl -sS --max-time 12 -o /dev/null -w 'HTTP %{http_code}\\n' "
                 "https://example.com || echo FAILED"),
                ("memory", "free -m | head -2"),
            ]:
                checks.info(label, run(command, timeout=25))

            # Screenshot of the desktop started by greetd's initial_session.
            capture_screenshot(checks, hmp, RESULT, "desktop.ppm",
                               "desktop screenshot")
            desktop_shot = True

            # End the autologin session: greetd must present the tuigreet TUI.
            checks.command(
                "terminate liveuser session", run,
                "loginctl terminate-user liveuser",
                lambda out: "NO MARKER" not in out
                and "fail" not in out.lower() and "error" not in out.lower(), 30)
            time.sleep(10)
            capture_screenshot(checks, hmp, RESULT, "greeter.ppm",
                               "greeter screenshot")
            checks.command("greeter processes", run,
                           "pgrep -a 'tuigreet|greetd' || true",
                           any_of("tuigreet", "greetd"), 20)

            # Log back in through tuigreet: username is pre-filled, password
            # is empty.
            for _ in range(2):
                hmp.cmd("sendkey ret", 1.0)
                time.sleep(1.5)
            time.sleep(15)
            capture_screenshot(checks, hmp, RESULT, "relogin.ppm",
                               "relogin screenshot")
            checks.command("processes after greeter login", run,
                           "pgrep -a 'cosmic-comp|noctalia|tuigreet' || true",
                           contains("cosmic-comp", "noctalia"), 20)
            checks.command("sessions after greeter login", run,
                           "loginctl list-sessions --no-legend", nonempty, 20)
    except Exception as exc:
        checks.check("probe completed", f"ERROR: {exc}", lambda _: False)
    finally:
        if not desktop_shot and hmp is not None:
            capture_screenshot(checks, hmp, RESULT, "desktop.ppm",
                               "desktop screenshot (fallback)")
        if ser is not None:
            ser.close()
    checks.finish()


if __name__ == "__main__":
    main()
