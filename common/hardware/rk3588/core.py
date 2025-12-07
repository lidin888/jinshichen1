"""RK3588 CPU core management - Lubancat-aligned minimal implementation.

Provides CPU core detection and affinity management for real-time processes.
Lubancat pattern: Keep it minimal, no DMA buffer management from Python.
"""

from __future__ import annotations

import gc
import os
import sys
from functools import lru_cache
from pathlib import Path


# RK3588 Core Groups (lubancat pattern)
BIG_CORES = [4, 5, 6, 7]  # A76 @ 2.256 GHz
LITTLE_CORES = [0, 1, 2, 3]  # A55 @ 1.8 GHz
ALL_CORES = [0, 1, 2, 3, 4, 5, 6, 7]


@lru_cache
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


class RK3588CoreManager:
  """Minimal RK3588 CPU core management following lubancat patterns.

  Provides:
  - Core detection (big/little clusters)
  - CPU affinity management
  - Core pool selection

  NO DMA buffer management - lubancat pattern is to let drivers handle it.
  """

  def __init__(self):
    """Initialize core manager with detected or default core lists."""
    self._big_cores = _cores_by_freq(max) or BIG_CORES
    self._little_cores = _cores_by_freq(min) or LITTLE_CORES
    self._all_cores = ALL_CORES

  def detect_big_cores(self) -> list[int]:
    """Return detected BIG cluster cores (A76 @ 2.256 GHz)."""
    return self._big_cores

  def detect_little_cores(self) -> list[int]:
    """Return detected LITTLE cluster cores (A55 @ 1.8 GHz)."""
    return self._little_cores

  def get_all_cores(self) -> list[int]:
    """Return all available cores (0-7 for RK3588)."""
    return self._all_cores

  def resolve_pool(self, pool: str | None, default: str = "little") -> list[int]:
    """Map a pool name to a concrete core list.

    Supports:
      - "little": detected LITTLE cluster (A55 cores)
      - "big": detected BIG cluster (A76 cores)
      - "all": all cores
      - Comma-separated list of integers (e.g., "0,1,2")

    Args:
      pool: Pool name or None to use default
      default: Default pool name if pool is None

    Returns:
      List of CPU core indices
    """
    name = (pool or default).strip().lower()
    if name == "big":
      return self._big_cores
    if name == "all":
      return self._all_cores
    try:
      # Custom numeric list
      if "," in name or name.isdigit():
        cores = [int(x) for x in name.split(",") if x.strip().isdigit()]
        return cores or self._little_cores
    except Exception:
      pass
    # Default and "little"
    return self._little_cores

  def get_pool(self, env_var: str | None = None, default: str = "little") -> list[int]:
    """Resolve a core pool using an optional env var, with platform defaults.

    Args:
      env_var: Environment variable name to read pool name from
      default: Default pool name if env var not set

    Returns:
      List of CPU core indices
    """
    env_value = os.getenv(env_var) if env_var else None
    return self.resolve_pool(env_value, default)

  def set_affinity(self, cores: list[int]) -> None:
    """Set CPU affinity to specified cores.

    Uses sched_setaffinity which allows kernel to migrate between assigned cores.

    Args:
      cores: List of CPU cores (0-7 for RK3588)
    """
    if sys.platform == 'linux':
      os.sched_setaffinity(0, cores)

  def config_realtime(self, cores: int | list[int], priority: int) -> None:
    """Configure process for real-time execution.

    Args:
      cores: Single core or list of cores to run on
      priority: SCHED_FIFO priority (1-99, higher = more important)
    """
    gc.disable()
    if sys.platform == 'linux':
      os.sched_setscheduler(0, os.SCHED_FIFO, os.sched_param(priority))
    c = cores if isinstance(cores, list) else [cores]
    self.set_affinity(c)

  def configure_recorder(self, priority: int = 1, pool: str | None = None) -> None:
    """Configure recorder/auxiliary daemon.

    Args:
      priority: SCHED_FIFO priority (default: 1)
      pool: Pool name override (default: from RECORDER_CORE_POOL env or "little")
    """
    pool_name = (pool or os.getenv("RECORDER_CORE_POOL", "little")).strip().lower()
    cores = self.resolve_pool(pool_name, default="little")
    self.config_realtime(cores, priority)


# Singleton instance
_core_manager: RK3588CoreManager | None = None


def get_core_manager() -> RK3588CoreManager:
  """Get the singleton RK3588CoreManager instance.

  Returns:
    Singleton RK3588CoreManager instance
  """
  global _core_manager
  if _core_manager is None:
    _core_manager = RK3588CoreManager()
  return _core_manager


# Backward compatibility function aliases
def detect_big_cores() -> list[int]:
  """Detect BIG cluster cores (backward compatibility alias)."""
  return get_core_manager().detect_big_cores()


def detect_little_cores() -> list[int]:
  """Detect LITTLE cluster cores (backward compatibility alias)."""
  return get_core_manager().detect_little_cores()


def resolve_core_pool(pool: str | None, default: str = "little") -> list[int]:
  """Resolve pool name to core list (backward compatibility alias)."""
  return get_core_manager().resolve_pool(pool, default)


def select_core_pool(env_var: str | None = None, default: str = "little") -> list[int]:
  """Select core pool from env var (backward compatibility alias)."""
  return get_core_manager().get_pool(env_var, default)


def set_core_affinity(cores: list[int]) -> None:
  """Set CPU affinity (backward compatibility alias)."""
  return get_core_manager().set_affinity(cores)


def config_realtime_process(cores: int | list[int], priority: int) -> None:
  """Configure real-time process (backward compatibility alias)."""
  return get_core_manager().config_realtime(cores, priority)


def configure_recorder_process(priority: int = 1, pool: str | None = None) -> None:
  """Configure recorder process (backward compatibility alias)."""
  return get_core_manager().configure_recorder(priority, pool)


__all__ = [
  'BIG_CORES',
  'LITTLE_CORES',
  'ALL_CORES',
  'RK3588CoreManager',
  'get_core_manager',
  'detect_big_cores',
  'detect_little_cores',
  'resolve_core_pool',
  'select_core_pool',
  'set_affinity',
  'config_realtime_process',
  'configure_recorder_process',
]
