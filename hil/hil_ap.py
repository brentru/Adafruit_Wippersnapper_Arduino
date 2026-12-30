"""Take the DUT's WiFi access point down and bring it up, for HIL tests of
WiFi drops and reconnects.

    ap = AccessPoint("ws-hil")
    ap.down()       # returns once the AP is off
    ap.up()         # returns once the AP is on
    ap.expect_client("e8:9f:6d:25:af:c0", timeout=30)

The AP is a NetworkManager profile on this host. Changing it needs
privileges the CI runner user doesn't have, so down() and up() start the
root-owned hil-ap-down.service and hil-ap-up.service, which
setup/install-hw-access.sh installs and allows it to start.
"""

import logging
import re
import subprocess
import time

INSTALL_HINT = "sudo hil/setup/install-hw-access.sh hil/hil-boards.json"
UNITS = {"up": "hil-ap-up.service", "down": "hil-ap-down.service"}
# The units allow nmcli 30s
SWITCH_TIMEOUT = 40

log = logging.getLogger("hil.ap")


class AccessPointError(Exception):
    """The AP can't be found or switched."""


class AccessPointTimeout(AccessPointError, AssertionError):
    """A client didn't join the AP in time: a test failure."""


def _run(*cmd, timeout=10):
    try:
        return subprocess.run(cmd, capture_output=True, text=True,
                              timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise AccessPointError(f"{' '.join(cmd)}: {e}") from e


def _nmcli(*args):
    result = _run("nmcli", "-e", "no", *args)
    if result.returncode != 0:
        raise AccessPointError(
            f"nmcli {' '.join(args)}: {result.stderr.strip()}")
    return result.stdout.splitlines()


def installed():
    """Whether install-hw-access.sh has installed the units."""
    return all(_run("systemctl", "cat", unit).returncode == 0
               for unit in UNITS.values())


class AccessPoint:
    def __init__(self, ssid):
        self.ssid = ssid
        self.uuid = self._find_profile()

    def _find_profile(self):
        """The UUID of the one AP-mode profile with this SSID."""
        found = []
        for line in _nmcli("-t", "-f", "UUID,TYPE", "connection", "show"):
            uuid, _, kind = line.partition(":")
            if kind == "802-11-wireless" and _nmcli(
                    "-g", "802-11-wireless.mode,802-11-wireless.ssid",
                    "connection", "show", uuid) == ["ap", self.ssid]:
                found.append(uuid)
        if len(found) != 1:
            raise AccessPointError(
                f"expected one NetworkManager AP profile with SSID "
                f"{self.ssid!r}, found {len(found)}")
        return found[0]

    def is_up(self):
        return _nmcli("-g", "GENERAL.STATE", "connection", "show",
                      self.uuid) == ["activated"]

    def up(self):
        """Bring the AP up; does nothing if it's up already."""
        self._switch("up")

    def down(self):
        """Take the AP down. It stays down until up() or a host reboot."""
        self._switch("down")

    def has_client(self, mac):
        """Whether the client with this MAC address has joined the AP, by the
        AP's own list. The list also has clients that are still joining, or
        failed to, so only one that's authorized (the password handshake is
        done) counts. A client that went silent stays listed for minutes,
        but down() clears the list."""
        device = _nmcli("-g", "GENERAL.DEVICES", "connection", "show",
                        self.uuid)
        if not device:
            return False  # the AP is down
        result = _run("/usr/sbin/iw", "dev", device[0], "station", "dump")
        if result.returncode != 0:
            raise AccessPointError(f"iw: {result.stderr.strip()}")
        for entry in result.stdout.lower().split("station ")[1:]:
            if entry.startswith(f"{mac.lower()} "):
                return re.search(r"^\s*authorized:\s*yes$", entry,
                                 re.MULTILINE) is not None
        return False

    def expect_client(self, mac, timeout, interval=0.2):
        """Wait for the client with this MAC address to join the AP."""
        start = time.monotonic()
        while not self.has_client(mac):
            if time.monotonic() - start > timeout:
                raise AccessPointTimeout(
                    f"{mac} didn't join {self.ssid} within {timeout}s")
            time.sleep(interval)
        log.info("%s joined %s after %.2fs", mac, self.ssid,
                 time.monotonic() - start)

    def _switch(self, state):
        start = time.monotonic()
        result = _run("systemctl", "--no-ask-password", "start", UNITS[state],
                      timeout=SWITCH_TIMEOUT)
        if result.returncode != 0:
            raise AccessPointError(
                f"cannot bring {self.ssid} {state}: {result.stderr.strip()}")
        if self.is_up() != (state == "up"):
            raise AccessPointError(
                f"{UNITS[state]} succeeded but {self.ssid} isn't {state}")
        log.info("%s is %s (took %.2fs)", self.ssid, state,
                 time.monotonic() - start)
