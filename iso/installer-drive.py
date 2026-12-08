#!/usr/bin/env python3
"""Drive the Calamares wizard in the test VM (1024x768 framebuffer)."""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from probe_util import Checks, Report, TEST_USER, TEST_PASSWORD

RESULT = sys.argv[1] if len(sys.argv) > 1 else "test-results/installer"
# QEMU absolute pointer coordinates scale to the 1024x768 framebuffer.
SX, SY = 32, 42.7


def qga(*args):
    return subprocess.run([sys.executable, os.path.join(HERE, "qga.py"), RESULT, *map(str, args)],
                          capture_output=True, text=True).stdout.strip()


def vmctl(*args):
    return subprocess.run([sys.executable, os.path.join(HERE, "vmctl.py"), RESULT, *map(str, args)],
                          capture_output=True, text=True).stdout.strip()


def click(x, y, pause=1.2):
    out = qga("click", int(x * SX), int(y * SY))
    time.sleep(pause)
    return out


def typ(text, pause=0.3):
    vmctl("type", text)
    time.sleep(pause)


def shot(name):
    subprocess.run([sys.executable, os.path.join(HERE, "vmctl.py"), RESULT, "screenshot", name],
                   capture_output=True, text=True)
    subprocess.run(["magick", os.path.join(RESULT, f"{name}.ppm"), os.path.join(RESULT, f"{name}.png")],
                   capture_output=True, text=True)


def log_tail(n=12):
    return qga("run", f"tail -{n} /tmp/calamares.log | tr -d '\\r' | tail -{n}")


def main():
    report = Report(os.path.join(RESULT, "drive-report.txt"))
    say = report.say
    checks = Checks(report)
    try:
        shot("step-welcome")
        # welcome -> location -> keyboard -> partition -> users
        for _ in range(4):
            click(881, 623)
        shot("step-users")

        # Users form (see the screenshot in step-users.png).
        click(295, 174); typ("Test User")
        click(295, 232); typ(TEST_USER)
        click(295, 294); typ("cosmalia-test")
        click(295, 357); typ(TEST_PASSWORD)
        click(500, 357); typ(TEST_PASSWORD)
        shot("step-users-filled")

        # users -> summary; the summary page's Next button sits lower.
        click(881, 623)
        shot("step-summary")
        click(881, 735, pause=2)

        # "Continue with installation?" confirmation dialog.
        click(615, 470, pause=3)
        shot("installing")
        say("installation started; polling...")

        completed = False
        for i in range(60):
            time.sleep(6)
            out = qga("run", "grep -iE 'installation failed|completion: succeeded|"
                             "installed Limine with entries|failed to' "
                             "/tmp/calamares.log | tail -4 || true")
            if i % 5 == 0:
                say(f"[{i * 6}s]", out.replace("\n", " | ") or "(no log markers yet)")
            if "installation failed" in out.lower():
                say("FAILURE DETECTED")
                break
            if "completion: succeeded" in out:
                say("INSTALLATION COMPLETED")
                completed = True
                break

        # No tail here: the postinstall messages are printed well before the
        # final "completion" lines and were being truncated out of the checks.
        final = qga("run", "grep -iE 'installation failed|completion: succeeded|"
                            "installed Limine with|installed system configured' "
                            "/tmp/calamares.log || true")
        say("final log markers:", final.replace("\n", " | "))
        shot("final-installed-page")
        say("--- log tail ---")
        say(log_tail())

        checks.check("calamares completion",
                     "completion: succeeded" if completed else "NO SUCCESS MARKER",
                     "completion: succeeded")
        checks.check("no installation failure",
                     final or "(no markers)",
                     lambda out: "installation failed" not in out.lower())
        # The postinstall/limine shellprocess output is not captured in the
        # live Calamares log. installed-probe.py asserts those results on the
        # installed disk, so keep these as evidence here rather than checks.
        checks.info("postinstall/limine markers (verified on installed disk)",
                    final or "(no markers in the live log)")
    except Exception as exc:
        checks.check("drive completed", f"ERROR: {exc}", lambda _: False)
    checks.finish()


if __name__ == "__main__":
    main()
