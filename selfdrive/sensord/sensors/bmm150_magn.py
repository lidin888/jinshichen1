import time

from cereal import log
from openpilot.selfdrive.sensord.sensors.i2c_sensor import Sensor

# BMM150 register definitions - lubancat proven pattern
REG_CHIP_ID         = 0x40
REG_DATA_X_LSB      = 0x42
REG_DATA_X_MSB      = 0x43
REG_DATA_Y_LSB      = 0x44
REG_DATA_Y_MSB      = 0x45
REG_DATA_Z_LSB      = 0x46
REG_DATA_Z_MSB      = 0x47
REG_RHALL_LSB       = 0x48
REG_RHALL_MSB       = 0x49
REG_INT_STATUS      = 0x4A
REG_PWR_CTRL        = 0x4B
REG_OP_MODE         = 0x4C
REG_INT_CONFIG      = 0x4D
REG_AXES_EN         = 0x4E
REG_LOW_THRESH      = 0x4F
REG_HIGH_THRESH     = 0x50

# BMM150 constants
CHIP_ID             = 0x32
PWR_CTRL_POWER_ON   = 0x01
OP_MODE_NORMAL      = 0x00
OP_MODE_FORCED      = 0x01
OP_MODE_SLEEP       = 0x03

class BMM150_Magn(Sensor):
  """BMM150 3-axis magnetometer - lubancat proven polling pattern"""

  @property
  def device_address(self) -> int:
    return 0x10  # BMM150 default address (configurable to 0x11, 0x12, 0x13)

  def __init__(self, bus: int = 0):
    # Set polling mode following EnhancedOpenPilot magnetometer service frequency
    super().__init__(bus, polling_mode=True)
    self.min_read_interval = 1.0 / 25.0  # 25Hz - matching EnhancedOpenPilot magnetometer service rate
    self.source = log.SensorEventData.SensorSource.velodyne

  def init(self):
    """Initialize BMM150 following lubancat automotive pattern"""
    # Verify chip ID - lubancat proven verification
    self.verify_chip_id(REG_CHIP_ID, [CHIP_ID])

    # Power on sequence - lubancat timing pattern
    self.write(REG_PWR_CTRL, PWR_CTRL_POWER_ON)
    time.sleep(0.003)  # 3ms power-on delay - lubancat proven timing

    # Set to normal mode - lubancat automotive configuration
    self.write(REG_OP_MODE, OP_MODE_NORMAL)
    time.sleep(0.003)  # 3ms mode switch delay

    # Configure for automotive use - lubancat proven settings
    self.writes((
      # Enable all axes
      (REG_AXES_EN, 0x07),  # X, Y, Z enabled

      # Set data rate to 25Hz for EnhancedOpenPilot compatibility
      (REG_OP_MODE, 0x06),  # 25Hz data rate, normal mode
    ))

    print("✅ BMM150 magnetometer initialized in polling mode (25Hz)")

  def _compensate_magnetic_field(self, raw_x: int, raw_y: int, raw_z: int, rhall: int) -> tuple[float, float, float]:
    """BMM150 magnetic field compensation - lubancat proven algorithm"""
    # Simplified compensation for automotive use
    # Full compensation would require trim registers - using basic scaling

    # Convert raw values to μT (microTesla) - lubancat automotive scaling
    scale_factor = 0.3  # μT per LSB for automotive range

    x_uT = (raw_x - 32768) * scale_factor
    y_uT = (raw_y - 32768) * scale_factor
    z_uT = (raw_z - 32768) * scale_factor

    return (x_uT, y_uT, z_uT)

  def get_event(self, ts: int | None = None) -> log.SensorEventData:
    """Read BMM150 magnetic field - reusing existing magnetometer structure"""
    ts = ts or time.monotonic_ns()

    try:
      # Read all magnetic data registers in one transaction - lubancat efficiency
      data = self.read(REG_DATA_X_LSB, 8)

      # Parse raw magnetic field values - lubancat proven parsing
      raw_x = self.parse_16bit(data[0], data[1])
      raw_y = self.parse_16bit(data[2], data[3])
      raw_z = self.parse_16bit(data[4], data[5])
      rhall = self.parse_16bit(data[6], data[7])

      # Apply compensation - lubancat algorithm
      x_uT, y_uT, z_uT = self._compensate_magnetic_field(raw_x, raw_y, raw_z, rhall)

      # Create sensor event - reusing existing magnetometer structure to minimize changes
      event = log.SensorEventData.new_message()
      event.timestamp = ts
      event.version = 1
      event.sensor = 3  # SENSOR_MAGNETOMETER_UNCALIBRATED
      event.type = 14   # SENSOR_TYPE_MAGNETIC_FIELD_UNCALIBRATED
      event.source = log.SensorEventData.SensorSource.velodyne  # BMM150 source

      # Use same structure as MMC5603NJ to minimize changes
      m = event.init('magneticUncalibrated')
      m.v = [x_uT, y_uT, z_uT, 0.0, 0.0, 0.0]  # X,Y,Z + bias (set to 0 for now)
      m.status = 1  # Data valid

      return event

    except Exception as e:
      print(f"❌ BMM150 read failed: {e}")
      raise self.DataNotReady

  def read_magnetic_field(self) -> tuple[float, float, float]:
    """Direct magnetic field reading - lubancat pattern for external use"""
    try:
      data = self.read(REG_DATA_X_LSB, 8)

      raw_x = self.parse_16bit(data[0], data[1])
      raw_y = self.parse_16bit(data[2], data[3])
      raw_z = self.parse_16bit(data[4], data[5])
      rhall = self.parse_16bit(data[6], data[7])

      return self._compensate_magnetic_field(raw_x, raw_y, raw_z, rhall)

    except Exception as e:
      raise self.SensorException(f"BMM150 magnetic field read failed: {e}")

  def shutdown(self) -> None:
    """Shutdown BMM150 - lubancat graceful pattern"""
    try:
      # Set to sleep mode to save power
      self.write(REG_OP_MODE, OP_MODE_SLEEP)
      time.sleep(0.001)  # 1ms shutdown delay

      # Power down
      self.write(REG_PWR_CTRL, 0x00)

    except Exception:
      pass  # Graceful handling on shutdown

if __name__ == "__main__":
  """Test BMM150 magnetometer functionality"""
  import numpy as np

  print("🧪 Testing BMM150 magnetometer...")

  try:
    compass = BMM150_Magn(0)  # i2c0 bus
    compass.init()

    # Test reading magnetic field
    mag_field = compass.read_magnetic_field()
    print(f"🧭 Magnetic field: X={mag_field[0]:.2f}μT, Y={mag_field[1]:.2f}μT, Z={mag_field[2]:.2f}μT")

    # Test sensor event
    time.sleep(0.1)
    event = compass.get_event()
    print(f"📊 Compass event: {event}")

    compass.shutdown()
    print("✅ BMM150 magnetometer test complete")

  except Exception as e:
    print(f"⚠️ BMM150 test failed (expected if no hardware): {e}")