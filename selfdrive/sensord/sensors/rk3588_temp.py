import time
import os
from pathlib import Path

from cereal import log
from openpilot.selfdrive.sensord.sensors.i2c_sensor import Sensor

class RK3588_Temp(Sensor):
  """RK3588 SoC temperature sensor - lubancat proven pattern"""

  def __init__(self, bus: int = 0):
    # Temperature sensor doesn't use I2C, but inherit for consistency
    super().__init__(bus, polling_mode=True)
    self.min_read_interval = 1.0 / 2.0  # 2Hz - matching EnhancedOpenPilot temperatureSensor service rate
    self.source = log.SensorEventData.SensorSource.velodyne
    self.thermal_zones = []

  @property
  def device_address(self) -> int:
    # Not applicable for SoC temperature sensor
    return 0x00

  def _discover_thermal_zones(self):
    """Discover available RK3588 thermal zones - lubancat pattern"""
    thermal_zones = []
    thermal_base = Path("/sys/class/thermal")

    if not thermal_base.exists():
      return thermal_zones

    # Scan for thermal zones - lubancat discovery pattern
    for zone_path in thermal_base.glob("thermal_zone*"):
      try:
        zone_num = int(zone_path.name.replace("thermal_zone", ""))
        type_path = zone_path / "type"
        temp_path = zone_path / "temp"

        if type_path.exists() and temp_path.exists():
          with open(type_path) as f:
            zone_type = f.read().strip()

          thermal_zones.append({
            'number': zone_num,
            'type': zone_type,
            'path': str(temp_path)
          })

      except (ValueError, OSError):
        continue

    return thermal_zones

  def _read_thermal_zone(self, zone_path: str) -> float:
    """Read temperature from thermal zone - lubancat proven method"""
    try:
      with open(zone_path) as f:
        # Temperature is in millicelsius, convert to Celsius
        temp_mc = int(f.read().strip())
        return temp_mc / 1000.0
    except (OSError, ValueError):
      return 0.0

  def init(self):
    """Initialize RK3588 temperature monitoring - lubancat pattern"""
    self.thermal_zones = self._discover_thermal_zones()

    if not self.thermal_zones:
      raise self.SensorException("No RK3588 thermal zones found")

    # Log discovered zones for debugging
    zone_types = [zone['type'] for zone in self.thermal_zones]
    print(f"✅ RK3588 thermal zones discovered: {zone_types}")

  def get_event(self, ts: int | None = None) -> log.SensorEventData:
    """Read RK3588 SoC temperature - automotive thermal management"""
    if not self.thermal_zones:
      raise self.DataNotReady

    # Read primary thermal zone (usually thermal_zone0 = CPU)
    primary_zone = self.thermal_zones[0]
    temperature = self._read_thermal_zone(primary_zone['path'])

    # Validate temperature range for automotive safety
    if temperature < -40.0 or temperature > 125.0:
      print(f"⚠️ RK3588 temperature out of range: {temperature}°C")
      raise self.DataNotReady

    # Create sensor event
    event = log.SensorEventData.new_message()
    event.version = 1
    event.timestamp = ts or int(time.monotonic() * 1e9)
    event.source = self.source
    event.temperature = temperature  # Primary CPU temperature

    return event

  def read_all_temperatures(self) -> dict[str, float]:
    """Read all available thermal zones - lubancat comprehensive monitoring"""
    temperatures = {}

    for zone in self.thermal_zones:
      temp = self._read_thermal_zone(zone['path'])
      temperatures[zone['type']] = temp

    return temperatures

  def get_cpu_temperature(self) -> float:
    """Get CPU temperature specifically - lubancat automotive pattern"""
    for zone in self.thermal_zones:
      if 'cpu' in zone['type'].lower():
        return self._read_thermal_zone(zone['path'])

    # Fallback to first zone if no specific CPU zone
    if self.thermal_zones:
      return self._read_thermal_zone(self.thermal_zones[0]['path'])

    return 0.0

  def get_gpu_temperature(self) -> float:
    """Get GPU temperature specifically - lubancat pattern"""
    for zone in self.thermal_zones:
      if 'gpu' in zone['type'].lower():
        return self._read_thermal_zone(zone['path'])

    return 0.0

  def shutdown(self) -> None:
    """Shutdown temperature monitoring - no action needed"""
    pass

if __name__ == "__main__":
  """Test RK3588 temperature sensor functionality"""
  print("🧪 Testing RK3588 temperature sensor...")

  try:
    temp_sensor = RK3588_Temp(0)
    temp_sensor.init()

    # Test individual temperature readings
    cpu_temp = temp_sensor.get_cpu_temperature()
    gpu_temp = temp_sensor.get_gpu_temperature()
    print(f"🌡️  CPU: {cpu_temp:.1f}°C, GPU: {gpu_temp:.1f}°C")

    # Test all temperatures
    all_temps = temp_sensor.read_all_temperatures()
    print(f"🌡️  All zones: {all_temps}")

    # Test sensor event
    event = temp_sensor.get_event()
    print(f"📊 Temperature event: {event.temperature:.1f}°C")

    temp_sensor.shutdown()
    print("✅ RK3588 temperature sensor test complete")

  except Exception as e:
    print(f"⚠️ RK3588 temperature test failed (expected if no thermal zones): {e}")