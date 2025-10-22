import time
from datetime import datetime

from cereal import log
from openpilot.selfdrive.sensord.sensors.i2c_sensor import Sensor

class BM8563_RTC(Sensor):
  """BM8563 Real-Time Clock - lubancat proven polling pattern"""

  # BM8563 register definitions - from lubancat proven pattern
  REG_CONTROL1     = 0x00
  REG_CONTROL2     = 0x01
  REG_SECONDS      = 0x02
  REG_MINUTES      = 0x03
  REG_HOURS        = 0x04
  REG_DAYS         = 0x05
  REG_WEEKDAYS     = 0x06
  REG_MONTHS       = 0x07
  REG_YEARS        = 0x08

  # Control register bits
  CONTROL1_STOP    = 0x20  # Clock stop bit
  CONTROL2_TI_TP   = 0x10  # Timer interrupt enable
  CONTROL2_AF      = 0x08  # Alarm flag
  CONTROL2_TF      = 0x04  # Timer flag

  @property
  def device_address(self) -> int:
    return 0x51

  def __init__(self, bus: int = 0):
    # Set polling mode with 1Hz rate (RTC doesn't need high frequency)
    super().__init__(bus, polling_mode=True)
    self.min_read_interval = 1.0  # 1Hz - lubancat RTC pattern
    self.source = log.SensorEventData.SensorSource.velodyne

  def reset(self):
    """Reset BM8563 following lubancat pattern"""
    try:
      # Clear oscillator stop flag
      control1 = self.read(self.REG_CONTROL1, 1)[0]
      control1 &= ~self.CONTROL1_STOP
      self.write(self.REG_CONTROL1, control1)

      # Clear interrupt flags
      control2 = self.read(self.REG_CONTROL2, 1)[0]
      control2 &= ~(self.CONTROL2_AF | self.CONTROL2_TF)
      self.write(self.REG_CONTROL2, control2)

      time.sleep(0.01)  # 10ms settling time
    except Exception:
      pass  # Graceful handling if RTC not responding

  def init(self):
    """Initialize BM8563 following lubancat proven pattern"""
    try:
      # Verify RTC is responding by reading seconds register
      seconds_reg = self.read(self.REG_SECONDS, 1)[0]

      # Check for valid BCD format (both nibbles should be <= 9)
      if ((seconds_reg & 0x0F) > 9) or ((seconds_reg >> 4) > 5):
        raise self.SensorException("BM8563 invalid seconds register")

      # Initialize control registers - lubancat pattern
      self.write(self.REG_CONTROL1, 0x00)  # Normal operation
      self.write(self.REG_CONTROL2, 0x00)  # Clear all flags

      print("✅ BM8563 RTC initialized in polling mode (1Hz)")

    except Exception as e:
      raise self.SensorException(f"BM8563 RTC initialization failed: {e}")

  def get_event(self, ts: int | None = None) -> log.SensorEventData:
    """Read RTC time following lubancat BCD conversion pattern"""
    try:
      # Read all time registers in one transaction - lubancat efficiency
      data = self.read(self.REG_SECONDS, 7)

      # Convert BCD to decimal - lubancat proven algorithm
      seconds = self.bcd_to_decimal(data[0] & 0x7F)  # Clear VL bit
      minutes = self.bcd_to_decimal(data[1] & 0x7F)
      hours = self.bcd_to_decimal(data[2] & 0x3F)    # Clear century bit
      days = self.bcd_to_decimal(data[3] & 0x3F)
      weekdays = data[4] & 0x07
      months = self.bcd_to_decimal(data[5] & 0x1F)
      years = 2000 + self.bcd_to_decimal(data[6])

      # Validate time values
      if not (0 <= seconds <= 59 and 0 <= minutes <= 59 and 0 <= hours <= 23 and
              1 <= days <= 31 and 1 <= months <= 12 and 2000 <= years <= 2099):
        raise self.SensorException("BM8563 invalid time values")

      # Create RTC datetime object
      rtc_datetime = datetime(years, months, days, hours, minutes, seconds)

      # Create sensor event
      event = log.SensorEventData.new_message()
      event.timestamp = ts or int(time.time_ns())
      event.version = 1
      event.sensor = 10  # Custom RTC sensor type
      event.type = 10    # Custom RTC type
      event.source = self.source

      # Store RTC data in gyroscope field (reusing existing structure)
      rtc_data = event.init('gyroscope')
      rtc_data.v = [
        float(rtc_datetime.timestamp()),  # Unix timestamp
        float(hours * 3600 + minutes * 60 + seconds),  # Seconds since midnight
        float(weekdays)  # Day of week
      ]
      rtc_data.status = 1

      return event

    except Exception as e:
      print(f"❌ BM8563 read failed: {e}")
      raise self.DataNotReady

  def read_datetime(self) -> datetime:
    """Direct datetime reading for system time sync - lubancat pattern"""
    try:
      data = self.read(self.REG_SECONDS, 7)

      seconds = self.bcd_to_decimal(data[0] & 0x7F)
      minutes = self.bcd_to_decimal(data[1] & 0x7F)
      hours = self.bcd_to_decimal(data[2] & 0x3F)
      days = self.bcd_to_decimal(data[3] & 0x3F)
      months = self.bcd_to_decimal(data[5] & 0x1F)
      years = 2000 + self.bcd_to_decimal(data[6])

      return datetime(years, months, days, hours, minutes, seconds)

    except Exception as e:
      raise self.SensorException(f"BM8563 datetime read failed: {e}")

  def write_datetime(self, dt: datetime):
    """Write datetime to RTC - lubancat proven pattern"""
    try:
      # Convert to BCD format
      seconds_bcd = self.decimal_to_bcd(dt.second)
      minutes_bcd = self.decimal_to_bcd(dt.minute)
      hours_bcd = self.decimal_to_bcd(dt.hour)
      days_bcd = self.decimal_to_bcd(dt.day)
      months_bcd = self.decimal_to_bcd(dt.month)
      years_bcd = self.decimal_to_bcd(dt.year - 2000)
      weekday = dt.weekday()  # 0=Monday, 6=Sunday

      # Write all time registers - lubancat atomic write pattern
      time_data = [
        seconds_bcd,
        minutes_bcd,
        hours_bcd,
        days_bcd,
        weekday,
        months_bcd,
        years_bcd
      ]

      for i, value in enumerate(time_data):
        self.write(self.REG_SECONDS + i, value)

      print(f"✅ BM8563 time set: {dt}")

    except Exception as e:
      raise self.SensorException(f"BM8563 datetime write failed: {e}")

  def shutdown(self) -> None:
    """Shutdown BM8563 - lubancat graceful pattern"""
    try:
      # No specific shutdown needed for RTC
      # RTC continues running on backup power
      pass
    except Exception:
      pass

if __name__ == "__main__":
  """Test BM8563 RTC functionality"""
  import numpy as np

  print("🧪 Testing BM8563 RTC...")

  try:
    rtc = BM8563_RTC(0)  # i2c0 bus
    rtc.init()

    # Test reading current time
    current_time = rtc.read_datetime()
    print(f"📅 Current RTC time: {current_time}")

    # Test sensor event
    time.sleep(0.1)
    event = rtc.get_event()
    print(f"📊 RTC event: {event}")

    rtc.shutdown()
    print("✅ BM8563 RTC test complete")

  except Exception as e:
    print(f"⚠️ BM8563 test failed (expected if no hardware): {e}")