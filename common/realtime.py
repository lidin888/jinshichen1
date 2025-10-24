"""Utilities for reading real time clocks and keeping soft real time constraints."""
import gc
import os
import sys
import time

from setproctitle import getproctitle

from openpilot.common.util import MovingAverage


# time step for each process
DT_CTRL = 0.01  # controlsd
DT_MDL = 0.05  # model
DT_HW = 0.5  # hardwared and manager
DT_DMON = 0.05  # driver monitoring


class Priority:
  # CORE 2
  # - modeld = 55
  # - camerad = 54
  CTRL_LOW = 51 # plannerd & radard

  # CORE 3
  # - socketd = 55
  CTRL_HIGH = 53


# RK3588 Core Groups (lubancat proven pattern)
# Big cores (A76) for ADAS critical path - high performance, low latency
BIG_CORES = [4, 5, 6, 7]  # A76 @ 2.256 GHz
# Small cores (A55) for support functions - energy efficient
LITTLE_CORES = [0, 1, 2, 3]  # A55 @ 1.8 GHz
# All cores - for non-critical processes (allows automatic migration)
ALL_CORES = [0, 1, 2, 3, 4, 5, 6, 7]


def set_core_affinity(cores: list[int]) -> None:
  """Set CPU affinity to specified cores with automatic failover.

  Uses sched_setaffinity which allows kernel to migrate between assigned cores
  if one fails or overheats. No hard isolation - flexible allocation.

  Args:
    cores: List of CPU cores (0-7 for RK3588)
  """
  if sys.platform == 'linux':
    os.sched_setaffinity(0, cores)


def config_realtime_process(cores: int | list[int], priority: int) -> None:
  """Configure process for real-time execution.

  Args:
    cores: Single core or list of cores to run on
    priority: SCHED_FIFO priority (1-99, higher = more important)

  RK3588 Best Practices (lubancat pattern):
  - ADAS critical path (controlsd, modeld, plannerd): Use BIG_CORES
  - Support functions (logging, bluetooth, calibration): Use LITTLE_CORES
  - Non-critical (debugging, telemetry): Use ALL_CORES for flexibility
  """
  gc.disable()
  if sys.platform == 'linux':
    os.sched_setscheduler(0, os.SCHED_FIFO, os.sched_param(priority))
  c = cores if isinstance(cores, list) else [cores, ]
  set_core_affinity(c)


class Ratekeeper:
  def __init__(self, rate: float, print_delay_threshold: float | None = 0.0) -> None:
    """Rate in Hz for ratekeeping. print_delay_threshold must be nonnegative."""
    self._interval = 1. / rate
    self._print_delay_threshold = print_delay_threshold
    self._frame = 0
    self._remaining = 0.0
    self._process_name = getproctitle()
    self._last_monitor_time = -1.
    self._next_frame_time = -1.

    self.avg_dt = MovingAverage(100)
    self.avg_dt.add_value(self._interval)

  @property
  def frame(self) -> int:
    return self._frame

  @property
  def remaining(self) -> float:
    return self._remaining

  @property
  def lagging(self) -> bool:
    expected_dt = self._interval * (1 / 0.9)
    return self.avg_dt.get_average() > expected_dt

  # Maintain loop rate by calling this at the end of each loop
  def keep_time(self) -> bool:
    lagged = self.monitor_time()
    if self._remaining > 0:
      time.sleep(self._remaining)
    return lagged

  # Monitors the cumulative lag, but does not enforce a rate
  def monitor_time(self) -> bool:
    if self._last_monitor_time < 0:
      self._next_frame_time = time.monotonic() + self._interval
      self._last_monitor_time = time.monotonic()

    prev = self._last_monitor_time
    self._last_monitor_time = time.monotonic()
    self.avg_dt.add_value(self._last_monitor_time - prev)

    lagged = False
    remaining = self._next_frame_time - time.monotonic()
    self._next_frame_time += self._interval
    if self._print_delay_threshold is not None and remaining < -self._print_delay_threshold:
      print(f"{self._process_name} lagging by {-remaining * 1000:.2f} ms")
      lagged = True
    self._frame += 1
    self._remaining = remaining
    return lagged
