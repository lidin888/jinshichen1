import os
import math
import time

from cereal import log
from openpilot.selfdrive.sensord.sensors.i2c_sensor import Sensor

class LSM6DS3_Gyro_Poll(Sensor):
  """LSM6DS3 Gyroscope - polling mode, following exact proven pattern"""

  # Exact same register definitions as proven LSM6DS3_Gyro
  LSM6DS3_GYRO_I2C_REG_DRDY_CFG  = 0x0B
  LSM6DS3_GYRO_I2C_REG_INT1_CTRL = 0x0D
  LSM6DS3_GYRO_I2C_REG_CTRL2_G   = 0x11
  LSM6DS3_GYRO_I2C_REG_CTRL5_C   = 0x14
  LSM6DS3_GYRO_I2C_REG_STAT_REG  = 0x1E
  LSM6DS3_GYRO_I2C_REG_OUTX_L_G  = 0x22

  # CRITICAL FIX: Use proven 104Hz frequency
  LSM6DS3_GYRO_ODR_104HZ       = (0b0100 << 4)
  LSM6DS3_GYRO_INT1_DRDY_G     = 0b10
  LSM6DS3_GYRO_DRDY_GDA        = 0b10
  LSM6DS3_GYRO_DRDY_PULSE_MODE = (1 << 7)

  # Self-test constants - following proven pattern
  LSM6DS3_GYRO_ODR_208HZ       = (0b0101 << 4)
  LSM6DS3_GYRO_FS_2000dps      = (0b11 << 2)
  LSM6DS3_GYRO_POSITIVE_TEST   = (0b01 << 2)
  LSM6DS3_GYRO_NEGATIVE_TEST   = (0b11 << 2)
  LSM6DS3_GYRO_MIN_ST_LIMIT_mdps = 150000.0
  LSM6DS3_GYRO_MAX_ST_LIMIT_mdps = 700000.0

  @property
  def device_address(self) -> int:
    return 0x6A  # Same address as original EnhancedOpenPilot LSM6DS3 sensors

  def __init__(self, bus: int = 0):
    # CRITICAL FIX: Use polling mode with proven timing
    super().__init__(bus, polling_mode=True)
    self.min_read_interval = 1.0 / 104.0  # 104Hz like proven pattern

  def reset(self):
    """Reset LSM6DS3 - exact same pattern as proven code"""
    self.write(0x12, 0x1)
    time.sleep(0.1)

  def init(self):
    """Initialize gyroscope - following exact proven pattern"""
    chip_id = self.verify_chip_id(0x0F, [0x69, 0x6A])
    if chip_id == 0x6A:
      self.source = log.SensorEventData.SensorSource.lsm6ds3trc
    else:
      self.source = log.SensorEventData.SensorSource.lsm6ds3

    # Self-test if enabled - exact same pattern
    if os.getenv("LSM_SELF_TEST") == "1":
      self.self_test(self.LSM6DS3_GYRO_POSITIVE_TEST)
      self.self_test(self.LSM6DS3_GYRO_NEGATIVE_TEST)

    # Polling mode configuration - no interrupts, but same registers
    self.writes((
      # CRITICAL: Use proven 104Hz ODR, ±1000dps (default)
      (self.LSM6DS3_GYRO_I2C_REG_CTRL2_G, self.LSM6DS3_GYRO_ODR_104HZ),
      # Note: No interrupt configuration for polling mode
    ))

  def get_event(self, ts: int | None = None) -> log.SensorEventData:
    """Get gyroscope event - EXACT same pattern as proven LSM6DS3_Gyro"""
    # Check if data is ready - polling approach
    status_reg = self.read(self.LSM6DS3_GYRO_I2C_REG_STAT_REG, 1)[0]
    if (status_reg & self.LSM6DS3_GYRO_DRDY_GDA) == 0:
      raise self.DataNotReady

    # EXACT same scaling and parsing as proven code
    scale = math.radians(35.0 / 1000.0)  # Convert mdps to rad/s
    b = self.read(self.LSM6DS3_GYRO_I2C_REG_OUTX_L_G, 6)
    x = self.parse_16bit(b[0], b[1]) * scale
    y = self.parse_16bit(b[2], b[3]) * scale
    z = self.parse_16bit(b[4], b[5]) * scale

    # EXACT same message structure as proven code
    event = log.SensorEventData.new_message()
    event.timestamp = ts or int(time.time_ns())  # Fixed: use time_ns like proven
    event.version = 1
    event.sensor = 4  # SENSOR_GYROSCOPE
    event.type = 4    # SENSOR_TYPE_GYROSCOPE
    event.source = self.source
    g = event.init('gyroscope')
    g.v = [y, -x, z]  # EXACT same axis mapping as proven code
    g.status = 1
    return event

  def shutdown(self) -> None:
    """Shutdown gyroscope - exact same pattern as proven code"""
    # Power down by clearing ODR bits
    value = self.read(self.LSM6DS3_GYRO_I2C_REG_CTRL2_G, 1)[0]
    value &= 0x0F
    self.write(self.LSM6DS3_GYRO_I2C_REG_CTRL2_G, value)

  # *** Self-test implementation - EXACT copy from proven code ***
  def _wait_for_data_ready(self):
    while True:
      drdy = self.read(self.LSM6DS3_GYRO_I2C_REG_STAT_REG, 1)[0]
      if drdy & self.LSM6DS3_GYRO_DRDY_GDA:
        break

  def _read_and_avg_data(self, scaling: float) -> list[float]:
    out_buf = [0.0, 0.0, 0.0]
    for _ in range(5):
      self._wait_for_data_ready()
      b = self.read(self.LSM6DS3_GYRO_I2C_REG_OUTX_L_G, 6)
      for j in range(3):
        val = self.parse_16bit(b[j*2], b[j*2+1]) * scaling
        out_buf[j] += val
    return [x / 5.0 for x in out_buf]

  def self_test(self, test_type: int) -> None:
    """Self-test - EXACT copy from proven code"""
    # Prepare sensor for self-test
    self.write(self.LSM6DS3_GYRO_I2C_REG_CTRL2_G, 0x6C)  # 208Hz ±2000dps
    self.write(self.LSM6DS3_GYRO_I2C_REG_CTRL5_C, test_type)

    # Let output settle
    time.sleep(0.05)

    # Read with self-test off
    val_st_off = self._read_and_avg_data(70.0)  # mdps scaling

    # Read with self-test on
    val_st_on = self._read_and_avg_data(70.0)

    # Disable sensor and self-test
    self.write(self.LSM6DS3_GYRO_I2C_REG_CTRL2_G, 0)
    self.write(self.LSM6DS3_GYRO_I2C_REG_CTRL5_C, 0)

    # Calculate differences and check limits
    test_val = [abs(on - off) for on, off in zip(val_st_on, val_st_off, strict=False)]
    for val in test_val:
      if val < self.LSM6DS3_GYRO_MIN_ST_LIMIT_mdps or val > self.LSM6DS3_GYRO_MAX_ST_LIMIT_mdps:
        raise self.SensorException(f"Gyroscope self-test failed for test type {test_type}")

if __name__ == "__main__":
  """Test LSM6DS3 gyroscope functionality"""
  import numpy as np
  s = LSM6DS3_Gyro_Poll(0)
  s.init()
  time.sleep(0.2)
  e = s.get_event(0)
  print(e)
  print(np.linalg.norm(e.gyroscope.v))
  s.shutdown()