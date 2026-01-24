"""Hardware watchdog integration for RK3588 platform.

Provides integration with the Linux hardware watchdog (/dev/watchdog)
for automatic system reset if the main process hangs.

RK3588 hardware watchdog features:
- Rockchip watchdog timer (rk_wdt)
- Default timeout: 60 seconds
- Magic close: 'V' to disable on close

Usage:
  from openpilot.common.hardware.rk3588.watchdog import HardwareWatchdog

  wd = HardwareWatchdog(timeout=30)
  wd.start()

  while running:
    # ... main loop work ...
    wd.kick()

  wd.stop()
"""

from __future__ import annotations

import fcntl
import os
import struct
import threading
import time
from pathlib import Path

# Watchdog ioctl commands (from linux/watchdog.h)
WDIOC_GETSUPPORT = 0x80285700
WDIOC_GETSTATUS = 0x80045701
WDIOC_GETBOOTSTATUS = 0x80045702
WDIOC_GETTEMP = 0x80045703
WDIOC_SETOPTIONS = 0x80045704
WDIOC_KEEPALIVE = 0x80045705
WDIOC_SETTIMEOUT = 0xC0045706
WDIOC_GETTIMEOUT = 0x80045707

# Options
WDIOS_DISABLECARD = 0x0001
WDIOS_ENABLECARD = 0x0002

# Magic close character
WATCHDOG_MAGIC_CLOSE = b'V'


class HardwareWatchdog:
  """Linux hardware watchdog interface for RK3588.

  Uses /dev/watchdog for system-level failure recovery.
  If the watchdog isn't kicked within the timeout, the system reboots.
  """

  def __init__(self, device: str = "/dev/watchdog", timeout: int = 30, kick_interval: float = 10.0):
    """Initialize hardware watchdog.

    Args:
      device: Path to watchdog device
      timeout: Watchdog timeout in seconds
      kick_interval: How often to kick in auto-kick mode (seconds)
    """
    self.device = device
    self.timeout = timeout
    self.kick_interval = kick_interval

    self._fd: int | None = None
    self._thread: threading.Thread | None = None
    self._running = False
    self._last_kick = 0.0

  @property
  def available(self) -> bool:
    """Check if hardware watchdog device exists."""
    return Path(self.device).exists()

  def start(self) -> bool:
    """Start the hardware watchdog.

    Returns:
      True if started successfully, False otherwise
    """
    if not self.available:
      print(f"⚠️ Hardware watchdog not available at {self.device}")
      return False

    try:
      # Open watchdog device (starts the timer)
      self._fd = os.open(self.device, os.O_WRONLY)

      # Set timeout
      timeout_bytes = struct.pack('I', self.timeout)
      fcntl.ioctl(self._fd, WDIOC_SETTIMEOUT, timeout_bytes)

      # Verify timeout was set
      actual = struct.unpack('I', fcntl.ioctl(self._fd, WDIOC_GETTIMEOUT, b'\x00' * 4))[0]
      print(f"✅ Hardware watchdog started (timeout={actual}s)")

      self._running = True
      self._last_kick = time.monotonic()

      return True

    except OSError as e:
      print(f"❌ Failed to start hardware watchdog: {e}")
      self._fd = None
      return False

  def kick(self) -> bool:
    """Kick (feed) the hardware watchdog.

    Must be called periodically to prevent system reset.

    Returns:
      True if kicked successfully
    """
    if self._fd is None:
      return False

    try:
      # Send keepalive
      fcntl.ioctl(self._fd, WDIOC_KEEPALIVE, 0)
      self._last_kick = time.monotonic()
      return True
    except OSError:
      return False

  def stop(self) -> None:
    """Stop the hardware watchdog gracefully.

    Sends magic close character to disable watchdog.
    """
    self._running = False

    if self._thread is not None:
      self._thread.join(timeout=2.0)
      self._thread = None

    if self._fd is not None:
      try:
        # Write magic close character to disable watchdog
        os.write(self._fd, WATCHDOG_MAGIC_CLOSE)
        os.close(self._fd)
        print("✅ Hardware watchdog stopped gracefully")
      except OSError:
        pass
      finally:
        self._fd = None

  def start_auto_kick(self) -> None:
    """Start background thread to auto-kick the watchdog.

    Useful when you want the watchdog to protect against
    complete system hangs but don't want manual kick calls.
    """
    if not self.start():
      return

    def _kick_thread():
      while self._running:
        self.kick()
        time.sleep(self.kick_interval)

    self._thread = threading.Thread(target=_kick_thread, daemon=True)
    self._thread.start()

  def get_time_left(self) -> float:
    """Get approximate time remaining before watchdog triggers."""
    if self._fd is None:
      return 0.0
    return max(0.0, self.timeout - (time.monotonic() - self._last_kick))

  def __enter__(self):
    self.start()
    return self

  def __exit__(self, exc_type, exc_val, exc_tb):
    self.stop()

  def __del__(self):
    self.stop()


# Global instance
_hw_watchdog: HardwareWatchdog | None = None


def get_hardware_watchdog(timeout: int = 30) -> HardwareWatchdog:
  """Get or create the global hardware watchdog instance."""
  global _hw_watchdog
  if _hw_watchdog is None:
    _hw_watchdog = HardwareWatchdog(timeout=timeout)
  return _hw_watchdog


# Integration with existing software watchdog
def kick_all_watchdogs():
  """Kick both software and hardware watchdogs."""
  from openpilot.common.watchdog import kick_watchdog

  # Software watchdog (process manager)
  kick_watchdog()

  # Hardware watchdog (if available)
  if _hw_watchdog is not None and _hw_watchdog._fd is not None:
    _hw_watchdog.kick()


__all__ = [
  'HardwareWatchdog',
  'get_hardware_watchdog',
  'kick_all_watchdogs',
]
