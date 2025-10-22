import time

from cereal import log
from openpilot.selfdrive.sensord.sensors.i2c_sensor import Sensor


class BH1750_Light(Sensor):
  """BH1750 ambient light sensor in continuous high-res mode."""

  POWER_DOWN = 0x00
  POWER_ON = 0x01
  RESET = 0x07
  CONT_HIGH_RES_MODE = 0x10  # 1 lx resolution, 120ms typical

  @property
  def device_address(self) -> int:
    return 0x23  # default address, can be 0x5C when ADDR high

  def __init__(self, bus: int = 0):
    super().__init__(bus, polling_mode=True)
    # Sensor integration time ~120 ms, allow a little margin
    self.min_read_interval = 0.15
    self.source = log.SensorEventData.SensorSource.rpr0521

  def _write_command(self, command: int) -> None:
    self.bus.write_byte(self.device_address, command)

  def reset(self) -> None:
    try:
      self._write_command(self.POWER_ON)
      time.sleep(0.01)
      self._write_command(self.RESET)
      time.sleep(0.01)
    except Exception:
      pass

  def init(self) -> None:
    try:
      self._write_command(self.POWER_ON)
      time.sleep(0.01)
      self._write_command(self.CONT_HIGH_RES_MODE)
      time.sleep(0.18)  # allow first conversion to complete
      print("✅ BH1750 ambient light sensor initialized (continuous high-res mode)")
    except Exception as e:
      raise self.SensorException(f"BH1750 init failed: {e}")

  def get_event(self, ts: int | None = None) -> log.SensorEventData:
    ts = ts or int(time.time_ns())
    try:
      data = self.bus.read_i2c_block_data(self.device_address, 0x00, 2)
      raw = (data[0] << 8) | data[1]
      # Datasheet: result / 1.2 = lux in continuous high resolution mode
      lux = raw / 1.2
      event = log.SensorEventData.new_message()
      event.timestamp = ts
      event.version = 1
      event.sensor = 5   # SENSOR_LIGHT
      event.type = 5     # SENSOR_TYPE_LIGHT
      event.source = self.source
      event.light = float(lux)
      return event
    except Exception as e:
      raise self.DataNotReady from e

  def shutdown(self) -> None:
    try:
      self._write_command(self.POWER_DOWN)
    except Exception:
      pass


if __name__ == "__main__":
  sensor = BH1750_Light(0)
  sensor.init()
  for _ in range(5):
    evt = sensor.get_event()
    print(f"Lux: {evt.light:.2f}")
    time.sleep(0.2)
  sensor.shutdown()
