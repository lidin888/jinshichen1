"""RK3588 Storage Management - SD Card and Data Directories.

Centralized storage management for RK3588 platform following lubancat patterns.
Provides unified interface for SD card detection, mounting, and fallback to
internal storage.

Key features:
- Automatic SD card detection and mount point discovery
- Graceful fallback to /data if SD card unavailable
- Storage statistics (used/free space)
- Health monitoring (write tests, filesystem checks)
- Thread-safe path caching

Usage:
  >>> from openpilot.common.hardware.rk3588.storage import get_storage_root
  >>> log_dir = get_storage_root() / "logs"
  >>> log_dir.mkdir(parents=True, exist_ok=True)

Reference: ~/lubancat examples for SD card mount patterns
"""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from pathlib import Path
from typing import Optional, Tuple

import logging

logger = logging.getLogger(__name__)


# ============================================================================
# Storage Path Configuration
# ============================================================================

# SD card mount points to check (in priority order)
SD_CARD_MOUNT_POINTS = [
  Path("/mnt/sdcard"),           # Standard mount point
  Path("/media/sdcard"),         # Alternative mount point
  Path("/mnt/sd-mmcblk1"),       # Device-specific mount
  Path("/media/sd-mmcblk1"),     # Alternative device-specific
  Path("/run/media/sdcard"),     # systemd automount
]

# Fallback storage (internal eMMC/flash)
FALLBACK_STORAGE = Path("/data")

# Minimum free space required (bytes)
MIN_FREE_SPACE_BYTES = 500 * 1024 * 1024  # 500 MB


# ============================================================================
# Storage Manager
# ============================================================================


class RK3588StorageManager:
  """Centralized storage manager for RK3588 platform.

  Manages SD card detection, mount point discovery, and provides
  graceful fallback to internal storage when SD card unavailable.

  This is the SINGLE SOURCE for storage paths on RK3588.
  """

  def __init__(self):
    self._cache_lock = threading.Lock()
    self._cached_root: Optional[Path] = None
    self._cached_is_sdcard: Optional[bool] = None
    self._last_check_time: float = 0.0
    self._check_interval: float = 10.0  # Re-check every 10 seconds

  # =========================================================================
  # Storage Root Detection
  # =========================================================================

  def get_storage_root(self, force_refresh: bool = False) -> Path:
    """Get the root storage directory (SD card or fallback).

    Returns SD card mount point if available and healthy, otherwise
    falls back to internal storage (/data).

    Args:
      force_refresh: Force re-detection instead of using cached value

    Returns:
      Path to storage root directory

    Example:
      >>> mgr = RK3588StorageManager()
      >>> root = mgr.get_storage_root()
      >>> print(root)
      Path('/mnt/sdcard')  # or Path('/data') if SD unavailable
    """
    current_time = time.time()

    # Use cache if available and recent
    if not force_refresh and self._cached_root is not None:
      if current_time - self._last_check_time < self._check_interval:
        return self._cached_root

    # Refresh storage detection
    with self._cache_lock:
      sd_card_path = self._find_sd_card()

      if sd_card_path and self._is_storage_healthy(sd_card_path):
        self._cached_root = sd_card_path
        self._cached_is_sdcard = True
        logger.info(f"✅ Using SD card storage: {sd_card_path}")
      else:
        self._cached_root = FALLBACK_STORAGE
        self._cached_is_sdcard = False
        if sd_card_path:
          logger.warning(f"⚠️ SD card unhealthy at {sd_card_path}, using fallback: {FALLBACK_STORAGE}")
        else:
          logger.info(f"ℹ️ No SD card detected, using fallback: {FALLBACK_STORAGE}")

      self._last_check_time = current_time
      return self._cached_root

  def _find_sd_card(self) -> Optional[Path]:
    """Find SD card mount point.

    Checks predefined mount points in priority order and verifies
    they are actually mounted and writable.

    Returns:
      Path to SD card mount point, or None if not found
    """
    for mount_point in SD_CARD_MOUNT_POINTS:
      if mount_point.exists() and mount_point.is_dir():
        # Verify it's actually mounted (not just an empty directory)
        if self._is_mounted(mount_point):
          return mount_point

    # Try to detect via /proc/mounts
    sd_card_from_mounts = self._find_sd_card_from_mounts()
    if sd_card_from_mounts:
      return sd_card_from_mounts

    return None

  def _is_mounted(self, path: Path) -> bool:
    """Check if path is a mount point.

    Args:
      path: Path to check

    Returns:
      True if path is a mount point
    """
    try:
      # Check if it's a mount point using stat
      path_stat = path.stat()
      parent_stat = path.parent.stat()
      # Different device numbers indicate a mount point
      return path_stat.st_dev != parent_stat.st_dev
    except Exception:
      return False

  def _find_sd_card_from_mounts(self) -> Optional[Path]:
    """Find SD card mount point from /proc/mounts.

    Returns:
      Path to SD card mount point, or None if not found
    """
    try:
      with open("/proc/mounts", "r") as f:
        for line in f:
          parts = line.split()
          if len(parts) >= 2:
            device, mount_point = parts[0], parts[1]
            # Look for SD card devices (mmcblk1, sd*)
            if "mmcblk1" in device or device.startswith("/dev/sd"):
              path = Path(mount_point)
              if path.exists() and path.is_dir():
                return path
    except Exception as e:
      logger.debug(f"Failed to read /proc/mounts: {e}")

    return None

  def _is_storage_healthy(self, path: Path) -> bool:
    """Check if storage is healthy and writable.

    Args:
      path: Path to check

    Returns:
      True if storage is healthy and has sufficient free space
    """
    try:
      # Check if writable
      if not os.access(path, os.W_OK):
        logger.warning(f"⚠️ Storage not writable: {path}")
        return False

      # Check free space
      stats = shutil.disk_usage(path)
      if stats.free < MIN_FREE_SPACE_BYTES:
        logger.warning(f"⚠️ Insufficient free space on {path}: {stats.free / 1024 / 1024:.1f} MB")
        return False

      # Try to create a test file
      test_file = path / ".storage_health_check"
      try:
        test_file.write_text("test")
        test_file.unlink()
      except Exception as e:
        logger.warning(f"⚠️ Write test failed on {path}: {e}")
        return False

      return True

    except Exception as e:
      logger.error(f"❌ Storage health check failed for {path}: {e}")
      return False

  # =========================================================================
  # Storage Information
  # =========================================================================

  def is_using_sdcard(self) -> bool:
    """Check if currently using SD card storage.

    Returns:
      True if using SD card, False if using fallback storage
    """
    self.get_storage_root()  # Ensure cache is fresh
    return self._cached_is_sdcard or False

  def get_storage_stats(self) -> Tuple[int, int, int]:
    """Get storage usage statistics.

    Returns:
      Tuple of (total_bytes, used_bytes, free_bytes)

    Example:
      >>> total, used, free = mgr.get_storage_stats()
      >>> print(f"Free: {free / 1024**3:.1f} GB")
      Free: 28.5 GB
    """
    root = self.get_storage_root()
    try:
      stats = shutil.disk_usage(root)
      return (stats.total, stats.used, stats.free)
    except Exception as e:
      logger.error(f"Failed to get storage stats for {root}: {e}")
      return (0, 0, 0)

  def get_storage_info(self) -> dict:
    """Get detailed storage information.

    Returns:
      Dict with storage details

    Example:
      >>> info = mgr.get_storage_info()
      >>> print(f"Location: {info['path']}, Type: {info['type']}")
      Location: /mnt/sdcard, Type: sdcard
    """
    root = self.get_storage_root()
    is_sdcard = self.is_using_sdcard()
    total, used, free = self.get_storage_stats()

    return {
      'path': str(root),
      'type': 'sdcard' if is_sdcard else 'internal',
      'mounted': root.exists(),
      'writable': os.access(root, os.W_OK) if root.exists() else False,
      'total_bytes': total,
      'used_bytes': used,
      'free_bytes': free,
      'free_gb': free / (1024 ** 3),
      'usage_percent': (used / total * 100) if total > 0 else 0,
    }

  # =========================================================================
  # Directory Management
  # =========================================================================

  def ensure_directory(self, subpath: str) -> Path:
    """Ensure a subdirectory exists under storage root.

    Args:
      subpath: Subdirectory path (e.g., "logs", "crashes", "videos")

    Returns:
      Path to created directory

    Example:
      >>> log_dir = mgr.ensure_directory("logs")
      >>> print(log_dir)
      Path('/mnt/sdcard/logs')
    """
    root = self.get_storage_root()
    directory = root / subpath
    directory.mkdir(parents=True, exist_ok=True)
    return directory

  def get_directory(self, subpath: str) -> Path:
    """Get path to subdirectory under storage root.

    Does NOT create the directory if it doesn't exist (use ensure_directory for that).

    Args:
      subpath: Subdirectory path

    Returns:
      Path to subdirectory
    """
    root = self.get_storage_root()
    return root / subpath

  # =========================================================================
  # Cleanup
  # =========================================================================

  def clear_cache(self) -> None:
    """Clear cached storage root (forces re-detection on next access)."""
    with self._cache_lock:
      self._cached_root = None
      self._cached_is_sdcard = None
      self._last_check_time = 0.0


# ============================================================================
# Singleton Instance
# ============================================================================

_storage_manager: Optional[RK3588StorageManager] = None
_manager_lock = threading.Lock()


def get_storage_manager() -> RK3588StorageManager:
  """Get the singleton RK3588StorageManager instance.

  Returns:
    Singleton RK3588StorageManager instance

  Example:
    >>> from openpilot.common.hardware.rk3588.storage import get_storage_manager
    >>> mgr = get_storage_manager()
    >>> root = mgr.get_storage_root()
  """
  global _storage_manager
  if _storage_manager is None:
    with _manager_lock:
      if _storage_manager is None:
        _storage_manager = RK3588StorageManager()
  return _storage_manager


# ============================================================================
# Convenience Functions
# ============================================================================


def get_storage_root(force_refresh: bool = False) -> Path:
  """Get the root storage directory (SD card or fallback).

  Convenience function that uses the singleton storage manager.

  Args:
    force_refresh: Force re-detection instead of using cached value

  Returns:
    Path to storage root directory

  Example:
    >>> from openpilot.common.hardware.rk3588.storage import get_storage_root
    >>> log_dir = get_storage_root() / "logs"
    >>> log_dir.mkdir(parents=True, exist_ok=True)
  """
  return get_storage_manager().get_storage_root(force_refresh)


def is_using_sdcard() -> bool:
  """Check if currently using SD card storage.

  Returns:
    True if using SD card, False if using fallback storage
  """
  return get_storage_manager().is_using_sdcard()


def get_storage_stats() -> Tuple[int, int, int]:
  """Get storage usage statistics.

  Returns:
    Tuple of (total_bytes, used_bytes, free_bytes)
  """
  return get_storage_manager().get_storage_stats()


def get_storage_info() -> dict:
  """Get detailed storage information.

  Returns:
    Dict with storage details
  """
  return get_storage_manager().get_storage_info()


def ensure_directory(subpath: str) -> Path:
  """Ensure a subdirectory exists under storage root.

  Args:
    subpath: Subdirectory path (e.g., "logs", "crashes", "videos")

  Returns:
    Path to created directory
  """
  return get_storage_manager().ensure_directory(subpath)


def get_directory(subpath: str) -> Path:
  """Get path to subdirectory under storage root.

  Args:
    subpath: Subdirectory path

  Returns:
    Path to subdirectory
  """
  return get_storage_manager().get_directory(subpath)


__all__ = [
  'RK3588StorageManager',
  'get_storage_manager',
  'get_storage_root',
  'is_using_sdcard',
  'get_storage_stats',
  'get_storage_info',
  'ensure_directory',
  'get_directory',
]
