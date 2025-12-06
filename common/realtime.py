"""Real-time utilities - platform-agnostic timing and rate control.

This module provides generic timing utilities that work across all hardware platforms.
Platform-specific core management is handled by the hardware abstraction layer.

For platform-specific core management:
  from openpilot.common.hardware import get_hardware
  hw = get_hardware()
  cores = hw.get_core_pool("big")
"""

from __future__ import annotations

import time
import threading


# Time step for each process (platform-agnostic)
DT_CTRL = 0.01  # controlsd
DT_MDL = 0.05  # model
DT_HW = 0.5  # hardwared and manager
DT_DMON = 0.05  # driver monitoring


class Priority:
  """Process priority levels (platform-agnostic)."""

  # CORE 2
  # - modeld = 55
  # - camerad = 54
  CTRL_LOW = 51  # plannerd & radard

  # CORE 3
  # - socketd = 55
  CTRL_HIGH = 53


class Ratekeeper:
  """Rate keeper for maintaining consistent function execution rates.

  Platform-agnostic implementation that works across all hardware.
  """

  def __init__(self, rate: float, print_delay_threshold: float | None = 0.0) -> None:
    """Rate keeper for functions.

    Args:
      rate: (Hz) frequency to run at
      print_delay_threshold: (s) if execution time exceeds this threshold, a warning is printed
    """
    self._interval = 1.0 / rate
    self._next_frame_time = time.monotonic() + self._interval
    self._print_delay_threshold = print_delay_threshold
    self._frame_count = 0
    self._remaining = 0.0
    self._lock = threading.Lock()

  @property
  def frame(self) -> int:
    """Get current frame count."""
    with self._lock:
      return self._frame_count

  @property
  def remaining(self) -> float:
    """Get remaining time until next frame."""
    with self._lock:
      return self._remaining

  def keep_time(self) -> bool:
    """Maintains rate by sleeping as needed.

    Returns:
      True if we're on time, False if we're behind schedule
    """
    with self._lock:
      current_time = time.monotonic()
      self._remaining = self._next_frame_time - current_time

      if self._remaining > 0:
        time.sleep(self._remaining)
      elif self._print_delay_threshold is not None and (-self._remaining > self._print_delay_threshold):
        print(f"Ratekeeper: missed frame, {-self._remaining:.2f}s behind")

      self._frame_count += 1
      self._next_frame_time += self._interval

      return self._remaining > 0


# Export only platform-agnostic utilities
__all__ = [
  'Ratekeeper',
  'DT_CTRL',
  'DT_MDL',
  'DT_HW',
  'DT_DMON',
  'Priority',
]
