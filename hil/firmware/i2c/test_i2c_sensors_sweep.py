"""
TEMPORARY (not for commit): how many I2C sensors polled at once it takes to
hit adafruit/Adafruit_Wippersnapper_Arduino#1245 (I2C crash / bus lockup).
test_i2c_sensors_independent_periods' check, with the first `count` sensors
of SWEEP_ORDER, the two slow drivers (BME688, MLX90632) added last. Marked
slow, so it only runs with --run-slow.
"""
import pytest

from test_i2c_sensors import PERIOD_INTERVALS, PERIODS, _period_run

SWEEP_ORDER = ["ina219", "max17048", "vcnl4040", "max44009", "bme688",
               "mlx90632d_med"]


@pytest.mark.slow
@pytest.mark.parametrize("count", range(1, len(SWEEP_ORDER) + 1),
                         ids=lambda n: f"{n}sensors")
@pytest.mark.parametrize("secrets_name", ["good"], indirect=True)
def test_i2c_sensors_count_sweep(board, secrets_name, flashed_board, serial,
                                 protomq, checkin, i2c_address_space,
                                 i2c_devices, component_definition,
                                 record_property, count):
    periods = {name: PERIODS[name] for name in SWEEP_ORDER[:count]}
    _period_run(serial, protomq, checkin, i2c_address_space, i2c_devices,
                component_definition, periods, PERIOD_INTERVALS,
                record_property)
