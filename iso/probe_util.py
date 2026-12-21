#!/usr/bin/env python3
"""Shared helpers for the QEMU probe scripts (Python 3 standard library only).

The probes all produce a plain-text report, run a number of assertions against
the guest and must still leave useful evidence behind when something goes
wrong.  Keeping that plumbing here makes each probe a straightforward list of
commands and expectations.
"""
import base64
import os
import re
import shlex
import socket
import sys
import time

# The installed (non-system) account: UID >= 1000, excluding the two accounts
# the live image leaves behind.  Used by the installed-system checks so the
# probe does not assume a particular username.
INSTALLED_USER_AWK = (
    "awk -F: '$3 >= 1000 && $3 < 65534 && $1 != \"nobody\" "
    "&& $1 != \"liveuser\" {print $1; exit}'"
)
INSTALLED_USER_SHELL = f"$(getent passwd | {INSTALLED_USER_AWK})"

# Credentials typed into the Calamares users page by installer-drive.py.
# users.conf sets setRootPassword/doReusePassword, so the same password also
# unlocks root on the installed system; the serial fallback tries the user
# first and escalates with sudo, then falls back to a direct root login.
TEST_USER = "testuser"
TEST_PASSWORD = "cosmaliatest"

ERROR_MARKERS = ("NO MARKER", "TIMEOUT", "QGA ERROR:", "ERROR:")
ANSI = re.compile(r"\x1b\[[0-9;?]*[a-zA-Z]")
OSC = re.compile(r"\x1b\][^\x07]*(?:\x07|\x1b\\)")


class Report:
    """Line-oriented report that is mirrored to stdout as it is written."""

    def __init__(self, path):
        parent = os.path.dirname(os.path.abspath(path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        self.path = path
        self.fh = open(path, "w")

    def say(self, *parts):
        msg = " ".join(str(x) for x in parts)
        print(msg, flush=True)
        self.fh.write(msg + "\n")
        self.fh.flush()

    def section(self, label):
        self.say(f"--- {label} ---")

    def close(self):
        if not self.fh.closed:
            self.fh.close()


def clean(text):
    """Strip ANSI/OSC escapes and CRs from serial-console output."""
    text = OSC.sub("", text)
    text = ANSI.sub("", text)
    text = re.sub(r"\x1b[78]", "", text)
    return text.replace("\r", "")


def connect(path, timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.connect(path)
            s.settimeout(2.0)
            return s
        except OSError:
            time.sleep(0.25)
    raise RuntimeError(f"could not connect to {path}")


def drain(s, wait=0.3):
    time.sleep(wait)
    out = b""
    s.setblocking(False)
    try:
        while True:
            chunk = s.recv(65536)
            if not chunk:
                break
            out += chunk
    except (BlockingIOError, OSError):
        pass
    s.setblocking(True)
    return clean(out.decode("utf-8", "replace"))


class SerialShell:
    """Marker-delimited command runner over a QEMU serial console.

    The installed system has no qemu-ga (the postinstall removes the
    packages), so this is the fallback
    transport for its checks.  Login tries the (user, password) pairs supplied
    by the caller, in order; installed-probe.py uses root with the Calamares
    password first because the installed username is discovered dynamically.
    """

    def __init__(self, path, timeout=180):
        self.s = connect(path, timeout=timeout)
        self.n = 0
        self.user = None
        self.root = False
        self.banner = ""

    def close(self):
        try:
            self.s.close()
        except OSError:
            pass

    def read_until(self, token, timeout=10, initial=""):
        out = initial
        deadline = time.time() + timeout
        while time.time() < deadline and token not in out:
            out += drain(self.s, 0.3)
        return out

    def wait_for_login(self, timeout=240):
        out = ""
        deadline = time.time() + timeout
        while time.time() < deadline:
            out += drain(self.s, 0.5)
            if "login:" in out:
                break
            # The socket may be connected after getty printed its prompt.
            self.s.sendall(b"\r")
        self.banner = out
        return out

    def login(self, candidates, timeout=240):
        """Try (user, password) pairs until one yields a usable shell."""
        if "login:" not in self.wait_for_login(timeout):
            return False
        for user, password in candidates:
            if self._try_login(user, password):
                self.user = user
                self.root = (user == "root")
                if not self.root and not self._become_root(password):
                    self._prime_sudo(password)
                return True
        return False

    def _try_login(self, user, password):
        self.s.sendall(b"\r")
        time.sleep(0.5)
        drain(self.s, 0.3)
        self.s.sendall((user + "\r").encode())
        prompt = self.read_until("password", timeout=8).lower()
        if "password" not in prompt and "login:" in prompt:
            return False
        self.s.sendall((password + "\r").encode())
        time.sleep(6)
        self.s.sendall(b"\r")
        time.sleep(1)
        self.s.sendall(b"echo __LOGIN_OK__\r")
        out = ""
        deadline = time.time() + 10
        # The echoed command contains the marker too; require the real output.
        while time.time() < deadline:
            out += drain(self.s, 0.4)
            if out.count("__LOGIN_OK__") >= 2:
                return True
            if "login incorrect" in out.lower():
                return False
        return False

    def _become_root(self, password):
        quoted = shlex.quote(password)
        # `cat` keeps the shell's stdin on the serial console after sudo has
        # consumed the password from the pipe.
        for opener in (f"(echo {quoted}; cat) | sudo -S -p '' sh",
                       f"(echo {quoted}; cat) | sudo -S -p '' -i"):
            self.s.sendall((opener + "\r").encode())
            time.sleep(2)
            uid = self.run("id -u", timeout=8).strip()
            if uid.splitlines()[-1:] == ["0"]:
                self.root = True
                return True
        return False

    def _prime_sudo(self, password):
        # Send this directly: run() would itself need sudo -n to work.
        self.s.sendall((f"echo {shlex.quote(password)} | sudo -S -p '' -v\r").encode())
        time.sleep(2)
        drain(self.s, 0.2)

    def run(self, command, timeout=20):
        """Run a shell command and return its stdout, marker-delimited."""
        self.n += 1
        begin, endmark = f"__B{self.n}__", f"__E{self.n}__"
        inner = command
        if not self.root:
            # base64 keeps quotes, pipes and $(...) intact through sudo -n.
            encoded = base64.b64encode(command.encode()).decode()
            inner = f"echo {encoded} | base64 -d | sudo -n sh -s"
        drain(self.s, 0.2)
        self.s.sendall((f"echo {begin}; {inner}; echo {endmark}\r").encode())
        out = ""
        deadline = time.time() + timeout
        while time.time() < deadline and out.count(endmark) < 2:
            out += drain(self.s, 0.3)
        lines = [l.strip() for l in out.split("\n") if l.strip()]
        try:
            b = max(i for i, l in enumerate(lines) if begin in l)
            e = max(i for i, l in enumerate(lines) if endmark in l)
        except ValueError:
            return "NO MARKER (timeout)"
        return "\n".join(lines[b + 1:e])


class Checks:
    """Record named checks, log their output and fail the process on errors."""

    def __init__(self, report):
        self.report = report
        self.total = 0
        self.failures = []
        self._finished = False

    @staticmethod
    def _validate(output, expect):
        if expect is None:
            return nonempty(output)
        if isinstance(expect, bool):
            return nonempty(output) if expect else not nonempty(output)
        if callable(expect):
            return bool(expect(output))
        if isinstance(expect, re.Pattern):
            return bool(expect.search(output))
        if isinstance(expect, (list, tuple, set)):
            return any(str(item) in output for item in expect)
        return str(expect) in output

    def check(self, label, output, expect=None):
        out = str(output).strip()
        ok = self._validate(out, expect)
        self.report.section(label)
        self.report.say(out)
        self.report.say(f"[{'PASS' if ok else 'FAIL'}] {label}")
        self.total += 1
        if not ok:
            self.failures.append(label)
        return ok

    def info(self, label, output):
        """Log informational output without asserting on it."""
        self.report.section(label)
        self.report.say(str(output).strip())

    def command(self, label, run, command, expect=None, timeout=30):
        return self.check(label, run(command, timeout=timeout), expect)

    def finish(self):
        """Summarise, close the report and exit(1) if any check failed."""
        if self._finished:
            return
        self._finished = True
        passed = self.total - len(self.failures)
        self.report.say(f"=== checks: {passed}/{self.total} passed ===")
        if self.failures:
            self.report.say("FAILED: " + ", ".join(self.failures))
        else:
            self.report.say("=== ALL CHECKS PASSED ===")
        self.report.close()
        if self.failures:
            sys.exit(1)


def nonempty(output):
    """True for a plausible, non-empty command result (no transport errors)."""
    out = str(output).strip()
    return bool(out) and not any(m in out for m in ERROR_MARKERS)


def contains(*parts):
    """Validator: all substrings must be present."""
    return lambda out: all(str(p) in out for p in parts)


def any_of(*parts):
    """Validator: at least one substring must be present."""
    return lambda out: any(str(p) in out for p in parts)


def capture_screenshot(checks, hmp, result, name, label=None):
    """Take an HMP screendump and assert the PPM is non-empty."""
    label = label or name
    path = os.path.join(result, name)
    try:
        hmp.cmd(f"screendump {path}", 2.0)
        size = os.path.getsize(path) if os.path.exists(path) else 0
        checks.check(label, f"{path} ({size} bytes)", lambda _: size > 0)
    except Exception as exc:
        checks.check(label, f"ERROR: screenshot failed: {exc}", lambda _: False)
    return path
