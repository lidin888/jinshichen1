"""RK3588 GPS/RTK Interface — UART7 (GPS) + UART2 (RTK).

Hardware configuration (EnhancedOpenPilot):
- /dev/ttyS7 (UART7): GPS receiver query (NMEA/UBX)
- /dev/ttyS2 (UART2): NTRIP RTK correction input

Best-in-class: Direct pyserial, no abstraction layers.
Follows lubancat serial pattern exactly.

Usage:
    from openpilot.common.hardware.rk3588.gps import GPSReader, RTKWriter, GPSConfig

    # GPS reading
    gps = GPSReader()
    gps.open()
    nmea = gps.read_nmea()
    gps.close()

    # RTK corrections
    rtk = RTKWriter()
    rtk.open()
    rtk.write_rtcm(correction_bytes)
    rtk.close()
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
  import serial
  from openpilot.common.params import Params


@dataclass(frozen=True)
class GPSConfig:
  """GPS hardware configuration for RK3588.

  UART pin mapping for EnhancedOpenPilot hardware:
  - UART7 (/dev/ttyS7): GPS receiver (NMEA/UBX protocol)
  - UART2 (/dev/ttyS2): RTK correction input (RTCM3 protocol)
  """

  gps_port: str = "/dev/ttyS7"  # UART7 - GPS receiver
  rtk_port: str = "/dev/ttyS2"  # UART2 - RTK corrections
  gps_baud: int = 115200
  rtk_baud: int = 115200
  timeout: float = 1.0


def is_gps_available(config: GPSConfig | None = None) -> bool:
  """Check if GPS hardware is present.

  Args:
      config: Optional GPS configuration, uses default if None

  Returns:
      True if GPS serial port exists
  """
  cfg = config or GPSConfig()
  return Path(cfg.gps_port).exists()


def is_rtk_available(config: GPSConfig | None = None) -> bool:
  """Check if RTK correction port is present.

  Args:
      config: Optional GPS configuration, uses default if None

  Returns:
      True if RTK serial port exists
  """
  cfg = config or GPSConfig()
  return Path(cfg.rtk_port).exists()


def get_gps_location_service(params: Params) -> str:
  """Get the appropriate GPS location service based on hardware availability.

  Args:
      params: Params instance for reading configuration

  Returns:
      "gpsLocationExternal" if u-blox available, else "gpsLocation"
  """
  if params.get_bool("UbloxAvailable"):
    return "gpsLocationExternal"
  return "gpsLocation"


class GPSReader:
  """Direct GPS serial reader — no abstraction.

  Reads NMEA sentences from the GPS receiver on UART7.
  Can also read UBX binary protocol for u-blox receivers.

  Example:
      reader = GPSReader()
      reader.open()
      while True:
          nmea = reader.read_nmea()
          if nmea:
              print(nmea)
      reader.close()
  """

  def __init__(self, config: GPSConfig | None = None):
    self.config = config or GPSConfig()
    self._ser: serial.Serial | None = None

  def open(self) -> None:
    """Open GPS serial port."""
    import serial as pyserial

    self._ser = pyserial.Serial(self.config.gps_port, self.config.gps_baud, timeout=self.config.timeout)

  def read_nmea(self) -> str | None:
    """Read one NMEA sentence.

    Returns:
        NMEA sentence string (e.g., "$GPGGA,...") or None if no data/error
    """
    if not self._ser:
      return None
    try:
      line = self._ser.readline().decode('ascii', errors='ignore').strip()
      return line if line.startswith('$') else None
    except Exception:
      return None

  def read_raw(self, size: int = 1024) -> bytes:
    """Read raw bytes from GPS port.

    Useful for UBX binary protocol.

    Args:
        size: Maximum bytes to read

    Returns:
        Raw bytes from serial port
    """
    if not self._ser:
      return b''
    return self._ser.read(size)

  def close(self) -> None:
    """Close GPS serial port."""
    if self._ser:
      self._ser.close()
      self._ser = None

  def __enter__(self):
    self.open()
    return self

  def __exit__(self, *args):
    self.close()


class RTKWriter:
  """Direct RTK correction writer — NTRIP to UART2.

  Writes RTCM3 correction data to the GPS receiver for RTK positioning.
  Typically receives data from an NTRIP client and forwards to receiver.

  Example:
      writer = RTKWriter()
      writer.open()
      # From NTRIP client
      writer.write_rtcm(correction_bytes)
      writer.close()
  """

  def __init__(self, config: GPSConfig | None = None):
    self.config = config or GPSConfig()
    self._ser: serial.Serial | None = None

  def open(self) -> None:
    """Open RTK serial port."""
    import serial as pyserial

    self._ser = pyserial.Serial(self.config.rtk_port, self.config.rtk_baud, timeout=self.config.timeout)

  def write_rtcm(self, data: bytes) -> int:
    """Write RTCM3 correction data.

    Args:
        data: RTCM3 binary data from NTRIP client

    Returns:
        Number of bytes written
    """
    if not self._ser:
      return 0
    return self._ser.write(data)

  def close(self) -> None:
    """Close RTK serial port."""
    if self._ser:
      self._ser.close()
      self._ser = None

  def __enter__(self):
    self.open()
    return self

  def __exit__(self, *args):
    self.close()


__all__ = [
  'GPSConfig',
  'GPSReader',
  'RTKWriter',
  'is_gps_available',
  'is_rtk_available',
  'get_gps_location_service',
]
