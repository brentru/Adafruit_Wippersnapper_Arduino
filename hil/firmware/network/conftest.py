"""Puts the digitalIO tests' helpers (digital/dio_helpers.py) on sys.path
for test_wifi_reconnect.py, which uses a pin to show the DUT still handles
the broker's messages."""

import sys
from pathlib import Path

DIGITAL_DIR = Path(__file__).resolve().parent.parent / "digital"
if str(DIGITAL_DIR) not in sys.path:
    sys.path.insert(0, str(DIGITAL_DIR))
