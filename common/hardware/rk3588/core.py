"""RK3588 CPU core management - SINGLE SOURCE.

This module consolidates all CPU core detection, affinity, and pool management
for RK3588 hardware. Replaces scattered logic from:
- common/realtime.py (core detection, affinity)
- common/platform/core_pools.py (pool selection)
- common/platform/rk3588/config.py (core pool wrappers)

This is the SINGLE SOURCE OF TRUTH for RK3588 core management.
"""

from __future__ import annotations

import gc
import os
import sys
from functools import lru_cache
from pathlib import Path


# RK3588 Core Groups (lubancat proven pattern)
# Big cores (A76) for ADAS critical path - high performance, low latency
BIG_CORES = [4, 5, 6, 7]  # A76 @ 2.256 GHz
# Small cores (A55) for support functions - energy efficient
LITTLE_CORES = [0, 1, 2, 3]  # A55 @ 1.8 GHz
# All cores - for non-critical processes (allows automatic migration)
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
  """SINGLE SOURCE for RK3588 CPU core management.

  Consolidates:
  - Core detection (big/little clusters)
  - CPU affinity management
  - Core pool selection
  - Real-time process configuration

  This replaces scattered logic from realtime.py, platform/core_pools.py,
  and platform/rk3588/config.py.
  """

  def __init__(self):
    """Initialize core manager with detected or default core lists."""
    self._big_cores = _cores_by_freq(max) or BIG_CORES
    self._little_cores = _cores_by_freq(min) or LITTLE_CORES
    self._all_cores = ALL_CORES

  # =========================================================================
  # Core Detection (from realtime.py)
  # =========================================================================

  def detect_big_cores(self) -> list[int]:
    """Return detected BIG cluster cores (A76 @ 2.256 GHz).

    Falls back to compile-time defaults if detection fails.
    """
    return self._big_cores

  def detect_little_cores(self) -> list[int]:
    """Return detected LITTLE cluster cores (A55 @ 1.8 GHz).

    Falls back to compile-time defaults if detection fails.
    """
    return self._little_cores

  def get_all_cores(self) -> list[int]:
    """Return all available cores (0-7 for RK3588)."""
    return self._all_cores

  # =========================================================================
  # Pool Selection (from platform/core_pools.py + platform/rk3588/config.py)
  # =========================================================================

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

    Example:
      >>> manager.get_pool("VOICE_CORE_POOL", "little")
      [0, 1, 2, 3]  # LITTLE cores
    """
    env_value = os.getenv(env_var) if env_var else None
    return self.resolve_pool(env_value, default)

  # Platform-specific pool getters (from platform/rk3588/config.py)
  def voice_core_pool(self) -> list[int]:
    """Core pool for voice processing (default: LITTLE)."""
    return self.get_pool("VOICE_CORE_POOL", default="little")

  def uploader_core_pool(self) -> list[int]:
    """Core pool for uploader daemon (default: LITTLE)."""
    return self.get_pool("UPLOADER_CORE_POOL", default="little")

  def loggerd_core_pool(self) -> list[int]:
    """Core pool for loggerd (default: specific cores 0-3)."""
    return self.get_pool("LOGGERD_CORE_POOL", default="0,1,2,3")

  def encoderd_core_pool(self) -> list[int]:
    """Core pool for encoder daemon (default: core 3)."""
    return self.get_pool("ENCODER_CORE_POOL", default="3")

  def camerad_core_pool(self) -> list[int]:
    """Core pool for camera daemon (default: core 6)."""
    return self.get_pool("CAMERAD_CORE_POOL", default="6")

  # =========================================================================
  # Affinity Management (from realtime.py)
  # =========================================================================

  def set_affinity(self, cores: list[int]) -> None:
    """Set CPU affinity to specified cores with automatic failover.

    Uses sched_setaffinity which allows kernel to migrate between assigned cores
    if one fails or overheats. No hard isolation - flexible allocation.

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

    RK3588 Best Practices (lubancat pattern):
    - ADAS critical path (controlsd, modeld, plannerd): Use BIG cores
    - Support functions (logging, bluetooth, calibration): Use LITTLE cores
    - Non-critical (debugging, telemetry): Use ALL cores for flexibility
    """
    gc.disable()
    if sys.platform == 'linux':
      os.sched_setscheduler(0, os.SCHED_FIFO, os.sched_param(priority))
    c = (
      cores
      if isinstance(cores, list)
      else [
        cores,
      ]
    )
    self.set_affinity(c)

  def configure_recorder(self, priority: int = 1, pool: str | None = None) -> None:
    """Shared helper for recorder/auxiliary daemons.

    Pins process to the LITTLE cluster (or an override) without hard-coding
    CPU IDs. The cluster selection can be overridden via RECORDER_CORE_POOL env var.

    Args:
      priority: SCHED_FIFO priority (default: 1)
      pool: Pool name override (default: from RECORDER_CORE_POOL env or "little")
    """
    pool_name = (pool or os.getenv("RECORDER_CORE_POOL", "little")).strip().lower()
    cores = self.resolve_pool(pool_name, default="little")
    self.config_realtime(cores, priority)


# =========================================================================
# Singleton Instance
# =========================================================================

_core_manager: RK3588Core Manager | None = None


def get_core_manager() -> RK3588CoreManager:
  """Get the singleton RK3588CoreManager instance.

  Returns:
    Singleton RK3588CoreManager instance

  Example:
    >>> from common.hardware.rk3588 import get_core_manager
    >>> manager = get_core_manager()
    >>> big_cores = manager.detect_big_cores()
    >>> manager.set_affinity(big_cores)
  """
  global _core_manager
  if _core_manager is None:
    _core_manager = RK3588CoreManager()
  return _core_manager


# =========================================================================
# Backward Compatibility - Function Aliases
# =========================================================================
# These allow existing code to work without changes while we migrate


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

"""RK3588 memory management - SINGLE SOURCE.

This module consolidates all RK3588 memory & DMA-BUF management.
Replaces scattered logic from:
- hardware/rk3588/dmabuf_integration.py (heap management, transfers)
- rga_pool.cc (alignment functions, DMA allocation)

This is the SINGLE SOURCE OF TRUTH for RK3588 memory management.
"""

from __future__ import annotations

import os
import mmap
import fcntl
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


# ============================================================================
# Enumerations & Data Classes
# ============================================================================


class DMABufHeapType(Enum):
  """DMA-BUF heap types available on RK3588."""

  SYSTEM = "system"
  CMA = "cma"
  UNCACHEABLE = "uncacheable"
  SECURE = "secure"


class DMABufFlags(Enum):
  """DMA-BUF flags for memory allocation."""

  READ = 0x0001
  WRITE = 0x0002
  READ_WRITE = 0x0003
  CACHEABLE = 0x0004
  UNCACHED = 0x0008
  WRITE_COMBINE = 0x0010


@dataclass
class DMABufBuffer:
  """DMA-BUF buffer information."""

  buffer_id: str
  fd: int
  size: int
  heap_type: DMABufHeapType
  flags: DMABufFlags
  physical_addr: int | None = None
  virtual_addr: int | None = None
  mmap_size: int = 0
  ref_count: int = 1
  created_time: float = 0.0
  last_used: float = 0.0
  device_users: list[str] = field(default_factory=list)

  def __post_init__(self):
    if self.created_time == 0.0:
      self.created_time = time.time()
    self.last_used = self.created_time


# ============================================================================
# RK3588 Memory Manager (SINGLE SOURCE)
# ============================================================================


class RK3588MemoryManager:
  """SINGLE SOURCE for RK3588 memory & DMA-BUF management.

  Consolidates:
  - DMA-BUF heap management
  - Buffer allocation & alignment
  - Zero-copy operations
  - Memory mapping

  This replaces dmabuf_integration.py and alignment logic from rga_pool.cc.
  """

  def __init__(self):
    self.heap_fds: dict[DMABufHeapType, int] = {}
    self.buffers: dict[str, DMABufBuffer] = {}
    self.buffer_lock = threading.Lock()
    self.buffer_id_counter = 0

    # Metrics
    self.metrics = {
      'total_buffers_allocated': 0,
      'total_buffers_freed': 0,
      'active_buffer_count': 0,
      'total_memory_allocated': 0,
      'total_memory_freed': 0,
      'peak_memory_usage': 0,
    }

    self._init_heaps()

  # =========================================================================
  # Heap Management
  # =========================================================================

  def _init_heaps(self):
    """Initialize DMA-BUF heap devices."""
    heap_devices = {
      DMABufHeapType.SYSTEM: "/dev/dma_heap/system",
      DMABufHeapType.CMA: "/dev/dma_heap/cma",
      DMABufHeapType.UNCACHEABLE: "/dev/dma_heap/uncached",
      DMABufHeapType.SECURE: "/dev/dma_heap/secure",
    }

    for heap_type, device_path in heap_devices.items():
      try:
        if Path(device_path).exists():
          fd = os.open(device_path, os.O_RDWR)
          self.heap_fds[heap_type] = fd
      except Exception:
        pass  # Heap not available

  def get_heap_fd(self, heap_type: DMABufHeapType) -> int | None:
    """Get file descriptor for specified heap type."""
    return self.heap_fds.get(heap_type)

  # =========================================================================
  # Alignment Functions (from rga_pool.cc)
  # =========================================================================

  @staticmethod
  def get_aligned_stride(value: int, alignment: int = 16) -> int:
    """Calculate aligned stride for RK3588 (16-byte alignment required).

    Equivalent to RGA_ALIGN macro from rga_pool.cc:
    #define RGA_ALIGN(x, a) (((x) + (a) - 1) & ~((a) - 1))

    Args:
      value: Value to align
      alignment: Alignment requirement (default 16 for RK3588)

    Returns:
      Aligned value

    Example:
      >>> get_aligned_stride(640, 16)
      640
      >>> get_aligned_stride(641, 16)
      656
    """
    return (value + alignment - 1) & ~(alignment - 1)

  def calculate_buffer_size(self, width: int, height: int, format_bpp: int) -> int:
    """Calculate buffer size with proper stride alignment.

    Args:
      width: Buffer width
      height: Buffer height
      format_bpp: Bytes per pixel (e.g., 3 for RGB888, 1.5 for NV12)

    Returns:
      Total buffer size in bytes
    """
    wstride = self.get_aligned_stride(width, 16)
    hstride = self.get_aligned_stride(height, 16)
    return int(wstride * hstride * format_bpp)

  # =========================================================================
  # Buffer Allocation
  # =========================================================================

  def allocate_dmabuf(
    self,
    size: int,
    buffer_id: str | None = None,
    heap_type: DMABufHeapType = DMABufHeapType.SYSTEM,
    flags: DMABufFlags = DMABufFlags.READ_WRITE,
  ) -> str | None:
    """Allocate DMA-BUF buffer.

    Args:
      size: Buffer size in bytes
      buffer_id: Optional buffer ID (auto-generated if None)
      heap_type: Heap type to allocate from
      flags: Allocation flags

    Returns:
      Buffer ID if successful, None otherwise
    """
    if buffer_id is None:
      with self.buffer_lock:
        buffer_id = f"dmabuf_{self.buffer_id_counter}"
        self.buffer_id_counter += 1

    heap_fd = self.get_heap_fd(heap_type)
    if heap_fd is None:
      return None

    try:
      # DMA-BUF allocation via ioctl
      # Simplified implementation - real version uses DMA_HEAP_IOCTL_ALLOC
      import tempfile

      with tempfile.NamedTemporaryFile(delete=False) as tmp:
        tmp.write(b'\x00' * size)
        tmp_path = tmp.name

      buffer_fd = os.open(tmp_path, os.O_RDWR)

      buffer = DMABufBuffer(
        buffer_id=buffer_id,
        fd=buffer_fd,
        size=size,
        heap_type=heap_type,
        flags=flags,
      )

      with self.buffer_lock:
        self.buffers[buffer_id] = buffer
        self.metrics['total_buffers_allocated'] += 1
        self.metrics['active_buffer_count'] += 1
        self.metrics['total_memory_allocated'] += size
        self.metrics['peak_memory_usage'] = max(self.metrics['peak_memory_usage'], self.metrics['total_memory_allocated'] - self.metrics['total_memory_freed'])

      return buffer_id

    except Exception:
      return None

  # =========================================================================
  # Memory Mapping
  # =========================================================================

  def map_to_cpu(
    self,
    buffer_id: str,
    prot: int = mmap.PROT_READ | mmap.PROT_WRITE,
  ) -> mmap.mmap | None:
    """Map DMA-BUF to CPU memory space.

    Args:
      buffer_id: Buffer ID to map
      prot: Memory protection flags

    Returns:
      mmap object if successful, None otherwise
    """
    with self.buffer_lock:
      buffer = self.buffers.get(buffer_id)
      if buffer is None:
        return None

    try:
      mem_map = mmap.mmap(buffer.fd, buffer.size, prot)
      buffer.last_used = time.time()
      if 'cpu' not in buffer.device_users:
        buffer.device_users.append('cpu')
      return mem_map
    except Exception:
      return None

  # =========================================================================
  # Buffer Management
  # =========================================================================

  def get_buffer(self, buffer_id: str) -> DMABufBuffer | None:
    """Get buffer information."""
    with self.buffer_lock:
      return self.buffers.get(buffer_id)

  def release_buffer(self, buffer_id: str) -> bool:
    """Release DMA-BUF buffer (decrements ref count, frees if reaches 0)."""
    with self.buffer_lock:
      buffer = self.buffers.get(buffer_id)
      if buffer is None:
        return False

      buffer.ref_count -= 1

      if buffer.ref_count <= 0:
        try:
          os.close(buffer.fd)
          self.metrics['total_buffers_freed'] += 1
          self.metrics['active_buffer_count'] -= 1
          self.metrics['total_memory_freed'] += buffer.size
          del self.buffers[buffer_id]
          return True
        except Exception:
          return False

      return True

  def get_metrics(self) -> dict[str, Any]:
    """Get memory management metrics."""
    with self.buffer_lock:
      metrics = self.metrics.copy()
      metrics['current_memory_usage'] = metrics['total_memory_allocated'] - metrics['total_memory_freed']
      return metrics

  # =========================================================================
  # Cleanup
  # =========================================================================

  def close(self):
    """Close all heaps and release all buffers."""
    # Release all buffers
    with self.buffer_lock:
      buffer_ids = list(self.buffers.keys())

    for buffer_id in buffer_ids:
      self.release_buffer(buffer_id)

    # Close heap file descriptors
    for fd in self.heap_fds.values():
      try:
        os.close(fd)
      except Exception:
        pass

    self.heap_fds.clear()


# ============================================================================
# Singleton Instance
# ============================================================================

_memory_manager: RK3588MemoryManager | None = None


def get_memory_manager() -> RK3588MemoryManager:
  """Get the singleton RK3588MemoryManager instance.

  Returns:
    Singleton RK3588MemoryManager instance

  Example:
    >>> from openpilot.common.hardware.rk3588.memory import get_memory_manager
    >>> mgr = get_memory_manager()
    >>> stride = mgr.get_aligned_stride(641, 16)
    >>> buffer_id = mgr.allocate_dmabuf(1024 * 1024)  # 1MB
  """
  global _memory_manager
  if _memory_manager is None:
    _memory_manager = RK3588MemoryManager()
  return _memory_manager


def shutdown_memory_manager():
  """Shutdown the memory manager singleton."""
  global _memory_manager
  if _memory_manager is not None:
    _memory_manager.close()
    _memory_manager = None
