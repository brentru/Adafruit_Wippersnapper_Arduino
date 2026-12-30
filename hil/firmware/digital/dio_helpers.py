"""
Shared helpers for the digitalIO HIL tests (test_digital_out.py,
test_digital_in.py), also used by network/test_wifi_reconnect.py.
"""

# How long after checkin the DUT may take to handle a message, as the
# checkin fixture allows for the checkin itself.
CHECKIN_TIMEOUT = 30


def add_output(serial, protomq, uid, pin, value=None):
    """Send a digital.Add for pin as an output, with value as its initial
    write if given, leaving the sample mode, period and inversion empty,
    and expect the DUT to add it."""
    add = {"pin": pin, "gpioDirection": "D_OUTPUT"}
    if value is not None:
        add["write"] = {"pin": pin, "value": {"boolValue": value}}
    protomq.publish(uid, {"digital": {"add": add}})
    protomq.expect_b2d_message(uid, "digital.add", match=add, timeout=5)

    # DUT adds the pin as an output (D_OUTPUT = 3)
    serial.expect(r"^\[digital\] Added new pin:$", timeout=CHECKIN_TIMEOUT)
    serial.expect(rf"^Pin Name: {pin.lstrip('D')}$", timeout=5)
    serial.expect(r"^Direction: 3$", timeout=5)


def remove(serial, protomq, uid, pin):
    """Send a digital.Remove for pin and expect the DUT to remove it."""
    protomq.publish(uid, {"digital": {"remove": {"pin": pin}}})
    serial.expect(rf"^\[digital\] Pin removed: {pin.lstrip('D')}$", timeout=5)
