import time
import smbus2
import ctypes
from collections.abc import Iterable

from cereal import log

class Sensor:
  class SensorException(Exception):
    pass

  class DataNotReady(SensorException):
    pass

  def __init__(self, bus: int, polling_mode: bool = False) -> None:
    self.bus = smbus2.SMBus(bus)
    self.source = log.SensorEventData.SensorSource.velodyne  # unknown
    self.start_ts = 0.
    self.polling_mode = polling_mode
    self.last_read_time = 0.0
    self.min_read_interval = 0.01  # 10ms default minimum interval

  def __del__(self):
    self.bus.close()

  def read(self, addr: int, length: int) -> bytes:
    return bytes(self.bus.read_i2c_block_data(self.device_address, addr, length))

  def write(self, addr: int, data: int) -> None:
    self.bus.write_byte_data(self.device_address, addr, data)

  def writes(self, writes: Iterable[tuple[int, int]]) -> None:
    for addr, data in writes:
      self.write(addr, data)

  def verify_chip_id(self, address: int, expected_ids: list[int]) -> int:
    chip_id = self.read(address, 1)[0]
    assert chip_id in expected_ids
    return chip_id

  # Abstract methods that must be implemented by subclasses
  @property
  def device_address(self) -> int:
    raise NotImplementedError

  def reset(self) -> None:
    # optional.
    # not part of init due to shared registers
    pass

  def init(self) -> None:
    raise NotImplementedError

  def get_event(self, ts: int | None = None) -> log.SensorEventData:
    raise NotImplementedError

  def shutdown(self) -> None:
    raise NotImplementedError

  def is_data_valid(self) -> bool:
    if self.start_ts == 0:
      self.start_ts = time.monotonic()

    # unclear whether we need this...
    return (time.monotonic() - self.start_ts) > 0.5

  def can_read_data(self) -> bool:
    """Check if enough time has passed for next reading - lubancat polling pattern"""
    if not self.polling_mode:
      return True  # Interrupt mode - always read when called

    current_time = time.monotonic()
    if (current_time - self.last_read_time) >= self.min_read_interval:
      self.last_read_time = current_time
      return True
    return False

  def get_event_polling(self, ts: int | None = None) -> log.SensorEventData:
    """Polling-mode data reading with rate limiting - lubancat pattern"""
    if not self.can_read_data():
      raise self.DataNotReady

    return self.get_event(ts)

  # *** helpers ***
  @staticmethod
  def wait():
    # a standard small sleep
    time.sleep(0.005)

  @staticmethod
  def parse_16bit(lsb: int, msb: int) -> int:
    return ctypes.c_int16((msb << 8) | lsb).value

  @staticmethod
  def parse_20bit(b2: int, b1: int, b0: int) -> int:
    combined = ctypes.c_uint32((b0 << 16) | (b1 << 8) | b2).value
    return ctypes.c_int32(combined).value // (1 << 4)

  @staticmethod
  def bcd_to_decimal(bcd: int) -> int:
    """Convert BCD (Binary Coded Decimal) to decimal - lubancat RTC pattern"""
    return (bcd >> 4) * 10 + (bcd & 0x0F)

  @staticmethod
  def decimal_to_bcd(decimal: int) -> int:
    """Convert decimal to BCD - lubancat RTC pattern"""
    return ((decimal // 10) << 4) | (decimal % 10)
