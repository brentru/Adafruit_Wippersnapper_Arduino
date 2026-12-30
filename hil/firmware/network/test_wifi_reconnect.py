"""
HIL tests for what Adafruit Wippersnapper firmware does when its WiFi
network goes away and comes back.

Exercises:
- `src/Wippersnapper.cpp::NetworkFSM()`
- `src/Wippersnapper.cpp::pingBrokerV2()`
- `src/Wippersnapper.cpp::haltErrorV2()`
"""

import re

import pytest

from dio_helpers import add_output

# How long runNetFSM() may take to connect to WiFi and to the broker, as in
# test_wifi.py and test_mqtt.py.
WIFI_CONNECT_TIMEOUT = 150
MQTT_CONNECT_TIMEOUT = 120
# How long the DUT may take to rejoin the AP once it's back: a scan and two
# connect attempts, 5s each. Shorter than a halt and WDT reboot, which would
# also get it back on the AP.
WIFI_REJOIN_TIMEOUT = 30
# How long it may then take to get a ping through to the broker: a failed
# MQTT connect (about 4s), the 3s wait before the next, and the ping, 5s
# after it connects.
MQTT_AFTER_WIFI_TIMEOUT = 20
# The firmware's WDT timeout (WS_TIMEOUT_WDT): after a halt, the WDT
# reboots the board within this.
WS_TIMEOUT_WDT = 60
CHECKIN_TIMEOUT = 30

MAC_RE = re.compile(r"^MAC Address: ([0-9A-F:]{17})$")
PING_OK = r"^Sending MQTT PING: SUCCESS!$"
# The ROM's banner, the first line of every boot
BOOT = r"^rst:0x[0-9a-f]+ "


def write_high(serial, protomq, uid, pin):
    """The broker writes high to pin, an output, and the DUT handles it."""
    protomq.publish(uid, {"digital": {"write": {
        "pin": pin, "value": {"boolValue": True}}}})
    serial.expect(rf"^\[digital\] Writing: 1 to Pin {pin.lstrip('D')}$",
                  timeout=5)


@pytest.mark.parametrize("secrets_name", ["good"], indirect=True)
def test_wifi_short_drop(secrets_name, flashed_board, serial, protomq,
                         checkin, access_point):
    # --- Arrange ------------------------------------------------------
    # 1. DUT checks in and adds D14 as an output
    uid = checkin()
    mac = next(m.group(1) for line in reversed(serial.lines())
               if (m := MAC_RE.search(line.text)))
    add_output(serial, protomq, uid, "D14")

    # 2. Start right after a ping, so every run drops the AP at the same
    #    point
    serial.expect(PING_OK, timeout=15)
    dropped = serial.mark()

    # --- Act ----------------------------------------------------------
    # 3. The AP goes away and comes straight back. It's off for about 9s,
    #    so the DUT's next ping, 5s later, fails.
    access_point.down()
    access_point.up()

    # --- Assert -------------------------------------------------------
    # 4. The DUT noticed the drop
    serial.expect(r"^Sending MQTT PING: FAILURE! Running network FSM\.\.\.$",
                  timeout=10)

    # 5. It reconnects to WiFi. This asks the AP, as the DUT's log can say
    #    "Connected to WiFi!" while the AP is still off.
    access_point.expect_client(mac, timeout=WIFI_REJOIN_TIMEOUT)

    # 6. Then to MQTT right after: a ping gets through to the broker
    m = serial.expect(rf"{PING_OK}|ERROR \[RESET\]: .*",
                      timeout=MQTT_AFTER_WIFI_TIMEOUT)
    assert "ERROR" not in m.string, m.string

    # 7. It handles the broker's messages, and still has D14: a rebooted
    #    DUT would have lost it
    write_high(serial, protomq, uid, "D14")
    serial.assert_none(BOOT, since=dropped)


@pytest.mark.parametrize("secrets_name", ["good"], indirect=True)
def test_wifi_ap_absent_at_boot(board, secrets_name, flashed_board, serial,
                                power, device_uid, protomq, checkin,
                                access_point):
    # --- Arrange ------------------------------------------------------
    # 1. DUT checks in once. The broker keeps answering later checkins.
    uid = checkin()

    # --- Act ----------------------------------------------------------
    # 2. Power-cycle the DUT with the AP down
    access_point.down()
    serial.port_reset(board.entry, timeout=15, confirm_off=True, **power)

    # --- Assert -------------------------------------------------------
    # 3. The scan doesn't find the SSID, so NetworkFSM() halts until the WDT
    #    reboots the DUT. Which error depends on whether the scan sees any
    #    other network.
    serial.expect(r"^Running Network FSM\.\.\.$", timeout=30)
    serial.expect(r"ERROR \[RESET\]: ERROR: (Unable to find WiFi network|"
                  r"No WiFi networks found), rebooting soon\.\.\.$",
                  timeout=60)

    # 4. The AP comes up while the DUT is halted, so its next boot finds it
    access_point.up()
    serial.expect(BOOT, timeout=WS_TIMEOUT_WDT + 15)
    serial.expect(r"^ESP Reset Reason: WDT_Task$", timeout=30)

    # 5. That boot connects and checks in, with no help
    assert device_uid(timeout=60) == uid
    serial.expect(r"^Connected to WiFi!$", timeout=WIFI_CONNECT_TIMEOUT)
    serial.expect(r"^Connected to Adafruit IO$", timeout=MQTT_CONNECT_TIMEOUT)
    protomq.expect_d2b_message(uid, "checkin.request", timeout=CHECKIN_TIMEOUT)
    protomq.expect_d2b_message(uid, "checkin.complete",
                               timeout=CHECKIN_TIMEOUT)
    serial.expect(r"^Running app loop\.\.\.$", timeout=CHECKIN_TIMEOUT)

    # 6. It handles the broker's messages
    add_output(serial, protomq, uid, "D14")
    write_high(serial, protomq, uid, "D14")


@pytest.mark.parametrize("secrets_name", ["good"], indirect=True)
def test_wifi_lost_wdt_reboot(secrets_name, flashed_board, serial, protomq,
                              checkin, access_point):
    # --- Arrange ------------------------------------------------------
    # 1. With the AP up, DUT checks in and starts its app loop. A ping from
    #    after "Running app loop..." shows loop() is running.
    checkin()
    serial.expect(PING_OK, timeout=15)

    # --- Act ----------------------------------------------------------
    # 2. The AP goes away and stays away until the fixture's teardown
    access_point.down()

    # --- Assert -------------------------------------------------------
    # 3. The next ping fails, so pingBrokerV2() runs NetworkFSM()
    serial.expect(r"^Sending MQTT PING: FAILURE! Running network FSM\.\.\.$",
                  timeout=30)

    # 4. NetworkFSM() gives up and halts, no longer feeding the WDT. Which
    #    error depends on whether it still saw WiFi as connected: if so, its
    #    5 MQTT connect attempts fail, else its scan doesn't find the SSID.
    serial.expect(r"ERROR \[RESET\]: ERROR: (Unable to connect to "
                  r"Adafruit\.IO MQTT|Unable to find WiFi network|"
                  r"No WiFi networks found), rebooting soon\.\.\.$",
                  timeout=MQTT_CONNECT_TIMEOUT)

    # 5. The WDT resets the DUT, and the firmware reports it as the reason
    serial.expect(BOOT, timeout=WS_TIMEOUT_WDT + 15)
    serial.expect(r"^ESP Reset Reason: WDT_Task$", timeout=30)
