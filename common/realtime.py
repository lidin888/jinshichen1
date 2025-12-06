"""Utilities for reading real time clocks and keeping soft real time constraints."""
import gc
import os
import sys
import time
from functools import lru_cache
from pathlib import Path

try:
  from setproctitle import getproctitle
except ImportError:
  def getproctitle() -> str:
    return ""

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


@lru_cache()
def _cpu_freq_map() -> dict[int, int]:
  """Discover per-core max frequency (kHz) from sysfs to detect clusters."""
  freq_map: dict[int, int] = {}
  base = Path("/sys/devices/system/cpu")
  for cpu_dir in base.glob("cpu[0-9]*"):
    try:
      idx = int(cpu_dir.name[3:])
    except ValueError:
      continue
    freq_file = cpu_dir / "cpufreq" / "cpuinfo_max_freq"
    if not freq_file.exists():
      continue
    try:
      freq = int(freq_file.read_text().strip())
      if freq > 0:
        freq_map[idx] = freq
    except Exception:
      continue
  return freq_map


def _cores_by_freq(extreme_fn) -> list[int] | None:
  freq_map = _cpu_freq_map()
  if not freq_map:
    return None
  target = extreme_fn(freq_map.values())
  cores = sorted([cpu for cpu, freq in freq_map.items() if freq == target])
  return cores or None


def detect_little_cores() -> list[int]:
  """Return detected LITTLE cluster cores, falling back to compile-time defaults."""
  return _cores_by_freq(min) or LITTLE_CORES


def detect_big_cores() -> list[int]:
  """Return detected BIG cluster cores, falling back to compile-time defaults."""
  return _cores_by_freq(max) or BIG_CORES


def resolve_core_pool(pool: str | None, default: str = "little") -> list[int]:
  """
  Map a pool name to a concrete core list. Supports:
    - "little": detected LITTLE cluster
    - "big": detected BIG cluster
    - "all": all cores
    - Comma-separated list of integers (e.g., "0,1,2")
  """
  name = (pool or default).strip().lower()
  if name == "big":
    return detect_big_cores()
  if name == "all":
    return ALL_CORES
  try:
    # Custom numeric list
    if "," in name or name.isdigit():
      cores = [int(x) for x in name.split(",") if x.strip().isdigit()]
      return cores or detect_little_cores()
  except Exception:
    pass
  # Default and "little"
  return detect_little_cores()


def select_core_pool(env_var: str | None = None, default: str = "little") -> list[int]:
  """Resolve a core pool using an optional env var, with platform defaults."""
  env_value = os.getenv(env_var) if env_var else None
  return resolve_core_pool(env_value, default)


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


def configure_recorder_process(priority: int = 1, pool: str | None = None) -> None:
  """
  Shared helper for recorder/auxiliary daemons to pin themselves to the
  LITTLE cluster (or an override) without hard-coding CPU IDs. The cluster
  selection can be overridden via RECORDER_CORE_POOL env var.
  """
  pool_name = (pool or os.getenv("RECORDER_CORE_POOL", "little")).strip().lower()
  if pool_name == "big":
    cores = detect_big_cores()
  elif pool_name == "all":
    cores = ALL_CORES
  else:
    cores = detect_little_cores()
  config_realtime_process(cores, priority)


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
