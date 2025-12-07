import os
import fcntl
import ctypes
import struct
from functools import cache
from typing import Optional, Dict, Tuple

# ============================================================================
# GPIO Character Device API (v1)
# ============================================================================

# Constants
GPIO_GET_LINEHANDLE_IOCTL = 0xC16CB403
GPIOHANDLE_GET_LINE_VALUES_IOCTL = 0xC040B408
GPIOHANDLE_SET_LINE_VALUES_IOCTL = 0xC040B409

GPIOHANDLE_REQUEST_INPUT = 0x01
GPIOHANDLE_REQUEST_OUTPUT = 0x02
GPIOHANDLE_REQUEST_ACTIVE_LOW = 0x04
GPIOHANDLE_REQUEST_OPEN_DRAIN = 0x08
GPIOHANDLE_REQUEST_OPEN_SOURCE = 0x10


class gpiohandle_request(ctypes.Structure):
  _fields_ = [
    ("lineoffsets", ctypes.c_uint32 * 64),
    ("flags", ctypes.c_uint32),
    ("default_values", ctypes.c_uint8 * 64),
    ("consumer_label", ctypes.c_char * 32),
    ("lines", ctypes.c_uint32),
    ("fd", ctypes.c_int),
  ]


class gpiohandle_data(ctypes.Structure):
  _fields_ = [
    ("values", ctypes.c_uint8 * 64),
  ]


# ============================================================================
# GPIO Manager
# ============================================================================


class GPIOManager:
  """Manages GPIO lines using the modern Character Device API."""

  def __init__(self):
    self._chip_cache: Dict[int, str] = {}  # base -> chip_path
    self._line_handles: Dict[int, int] = {}  # pin -> fd
    self._scan_chips()

  def _scan_chips(self):
    """Scan /sys/class/gpio to map global bases to chips."""
    # Note: We still use sysfs for discovery because it's the only reliable way
    # to map global legacy pin numbers (used by openpilot) to chips without
    # hardcoding per-board logic. Control is done via ioctl.
    try:
      for entry in os.scandir("/sys/class/gpio"):
        if entry.name.startswith("gpiochip"):
          try:
            with open(os.path.join(entry.path, "base"), "r") as f:
              base = int(f.read().strip())

            # Find corresponding /dev/gpiochipN
            # Usually the number in sysfs name matches /dev/gpiochipN index
            # e.g. /sys/class/gpio/gpiochip0 -> /dev/gpiochip0
            # But sometimes it's different. We assume standard naming first.
            idx = entry.name.replace("gpiochip", "")
            dev_path = f"/dev/gpiochip{idx}"

            if os.path.exists(dev_path):
              self._chip_cache[base] = dev_path
          except Exception:
            continue
    except Exception as e:
      print(f"GPIO scan failed: {e}")

  def _resolve_pin(self, pin: int) -> Tuple[Optional[str], int]:
    """Resolve global pin number to (chip_path, offset)."""
    # Find the chip with the largest base <= pin
    best_base = -1
    for base in self._chip_cache:
      if base <= pin and base > best_base:
        best_base = base

    if best_base == -1:
      return None, 0

    return self._chip_cache[best_base], pin - best_base

  def setup(self, pin: int, output: bool) -> bool:
    """Request a GPIO line handle."""
    chip_path, offset = self._resolve_pin(pin)
    if not chip_path:
      print(f"Could not resolve GPIO {pin}")
      return False

    # Close existing handle if any
    if pin in self._line_handles:
      os.close(self._line_handles[pin])
      del self._line_handles[pin]

    try:
      fd = os.open(chip_path, os.O_RDONLY)
    except OSError:
      print(f"Failed to open {chip_path}")
      return False

    req = gpiohandle_request()
    req.lineoffsets[0] = offset
    req.lines = 1
    req.flags = GPIOHANDLE_REQUEST_OUTPUT if output else GPIOHANDLE_REQUEST_INPUT
    req.consumer_label = b"openpilot_gpio"

    try:
      fcntl.ioctl(fd, GPIO_GET_LINEHANDLE_IOCTL, req)
      os.close(fd)  # Close chip fd, we have line fd now
    except OSError as e:
      print(f"GPIO ioctl failed for {pin}: {e}")
      os.close(fd)
      return False

    if req.fd < 0:
      print(f"Failed to get line handle for {pin}")
      return False

    self._line_handles[pin] = req.fd
    return True

  def set(self, pin: int, high: bool) -> None:
    """Set GPIO value."""
    if pin not in self._line_handles:
      if not self.setup(pin, True):
        return

    data = gpiohandle_data()
    data.values[0] = 1 if high else 0

    try:
      fcntl.ioctl(self._line_handles[pin], GPIOHANDLE_SET_LINE_VALUES_IOCTL, data)
    except OSError as e:
      print(f"GPIO set failed for {pin}: {e}")

  def get(self, pin: int) -> bool:
    """Get GPIO value."""
    if pin not in self._line_handles:
      if not self.setup(pin, False):
        return False

    data = gpiohandle_data()
    try:
      fcntl.ioctl(self._line_handles[pin], GPIOHANDLE_GET_LINE_VALUES_IOCTL, data)
      return bool(data.values[0])
    except OSError as e:
      print(f"GPIO get failed for {pin}: {e}")
      return False

  def cleanup(self):
    for fd in self._line_handles.values():
      try:
        os.close(fd)
      except OSError:
        pass
    self._line_handles.clear()


# Singleton
_gpio_manager = GPIOManager()

# ============================================================================
# Public API (Compatible with old gpio.py)
# ============================================================================


def gpio_init(pin: int, output: bool) -> None:
  _gpio_manager.setup(pin, output)


def gpio_set(pin: int, high: bool) -> None:
  _gpio_manager.set(pin, high)


def gpio_read(pin: int) -> bool | None:
  return _gpio_manager.get(pin)


def gpio_export(pin: int) -> None:
  # No-op for chardev API, but kept for compatibility
  pass


# ============================================================================
# IRQ Helpers (Keep existing)
# ============================================================================


@cache
def get_irq_action(irq: int) -> list[str]:
  try:
    with open(f"/sys/kernel/irq/{irq}/actions") as f:
      actions = f.read().strip().split(',')
      return actions
  except FileNotFoundError:
    return []


def get_irqs_for_action(action: str) -> list[str]:
  ret = []
  with open("/proc/interrupts") as f:
    for l in f.readlines():
      irq = l.split(':')[0].strip()
      if irq.isdigit() and action in get_irq_action(irq):
        ret.append(irq)
  return ret


# ============================================================================
# Legacy/Event Helpers
# ============================================================================


class gpioevent_data(ctypes.Structure):
  _fields_ = [
    ("timestamp", ctypes.c_uint64),
    ("id", ctypes.c_uint32),
  ]


class gpioevent_request(ctypes.Structure):
  _fields_ = [
    ("lineoffset", ctypes.c_uint32),
    ("handleflags", ctypes.c_uint32),
    ("eventflags", ctypes.c_uint32),
    ("label", ctypes.c_char * 32),
    ("fd", ctypes.c_int),
  ]


def gpiochip_get_ro_value_fd(label: str, gpiochip_id: int, pin: int) -> int:
  GPIOEVENT_REQUEST_BOTH_EDGES = 0x3
  GPIOHANDLE_REQUEST_INPUT = 0x1
  GPIO_GET_LINEEVENT_IOCTL = 0xC030B404

  rq = gpioevent_request()
  rq.lineoffset = pin
  rq.handleflags = GPIOHANDLE_REQUEST_INPUT
  rq.eventflags = GPIOEVENT_REQUEST_BOTH_EDGES
  rq.label = label.encode('utf-8')[:31] + b'\0'

  fd = os.open(f"/dev/gpiochip{gpiochip_id}", os.O_RDONLY)
  fcntl.ioctl(fd, GPIO_GET_LINEEVENT_IOCTL, rq)
  os.close(fd)
  return int(rq.fd)
