#!/usr/bin/env python3
"""Tests for RK3588 storage manager.

Tests SD card detection, fallback behavior, health monitoring,
and path management.
"""

import os
import tempfile
import time
from pathlib import Path
from unittest.mock import Mock, patch, MagicMock

import pytest

from openpilot.common.hardware.rk3588.storage import (
  RK3588StorageManager,
  get_storage_manager,
  get_storage_root,
  is_using_sdcard,
  get_storage_stats,
  get_storage_info,
  ensure_directory,
  get_directory,
  SD_CARD_MOUNT_POINTS,
  FALLBACK_STORAGE,
  MIN_FREE_SPACE_BYTES,
)


class TestRK3588StorageManager:
  """Test suite for RK3588StorageManager class."""

  def test_initialization(self):
    """Test manager initializes with default state."""
    mgr = RK3588StorageManager()
    assert mgr._cached_root is None
    assert mgr._cached_is_sdcard is None
    assert mgr._last_check_time == 0.0
    assert mgr._check_interval == 10.0

  def test_fallback_when_no_sd_card(self, tmp_path):
    """Test fallback to internal storage when no SD card found."""
    mgr = RK3588StorageManager()

    # Mock all mount points as non-existent
    with patch.object(Path, 'exists', return_value=False):
      with patch.object(mgr, '_find_sd_card_from_mounts', return_value=None):
        root = mgr.get_storage_root()

    assert root == FALLBACK_STORAGE
    assert mgr._cached_is_sdcard is False

  def test_sd_card_detection(self, tmp_path):
    """Test SD card detection when mount point exists."""
    mgr = RK3588StorageManager()
    fake_sdcard = tmp_path / "sdcard"
    fake_sdcard.mkdir()

    # Create a test file to verify writability
    (fake_sdcard / ".storage_health_check").write_text("test")

    with patch('openpilot.common.hardware.rk3588.storage.SD_CARD_MOUNT_POINTS', [fake_sdcard]):
      with patch.object(mgr, '_is_mounted', return_value=True):
        with patch('shutil.disk_usage', return_value=MagicMock(free=1024**3, total=32*1024**3)):
          root = mgr.get_storage_root()

    assert root == fake_sdcard
    assert mgr._cached_is_sdcard is True

  def test_is_mounted_detection(self, tmp_path):
    """Test mount point detection via stat."""
    mgr = RK3588StorageManager()

    mount_point = tmp_path / "mount"
    mount_point.mkdir()

    # Same device as parent (not a mount point)
    assert mgr._is_mounted(mount_point) is False

  def test_health_check_no_write_permission(self, tmp_path):
    """Test health check fails when path not writable."""
    mgr = RK3588StorageManager()
    readonly_path = tmp_path / "readonly"
    readonly_path.mkdir(mode=0o444)

    is_healthy = mgr._is_storage_healthy(readonly_path)

    # Should fail because not writable
    assert is_healthy is False

  def test_health_check_insufficient_space(self, tmp_path):
    """Test health check fails when insufficient free space."""
    mgr = RK3588StorageManager()
    low_space_path = tmp_path / "lowspace"
    low_space_path.mkdir()

    with patch('shutil.disk_usage', return_value=MagicMock(free=100*1024*1024, total=1024**3)):
      # Only 100 MB free, less than MIN_FREE_SPACE_BYTES (500 MB)
      is_healthy = mgr._is_storage_healthy(low_space_path)

    assert is_healthy is False

  def test_health_check_write_test_failure(self, tmp_path):
    """Test health check fails when write test fails."""
    mgr = RK3588StorageManager()

    with patch('shutil.disk_usage', return_value=MagicMock(free=10*1024**3, total=32*1024**3)):
      with patch('os.access', return_value=True):
        with patch.object(Path, 'write_text', side_effect=PermissionError):
          is_healthy = mgr._is_storage_healthy(tmp_path)

    assert is_healthy is False

  def test_cache_expiration(self, tmp_path):
    """Test cache expires after check_interval seconds."""
    mgr = RK3588StorageManager()
    mgr._check_interval = 0.1  # 100ms for testing

    fake_sdcard = tmp_path / "sdcard"
    fake_sdcard.mkdir()

    with patch('openpilot.common.hardware.rk3588.storage.SD_CARD_MOUNT_POINTS', [fake_sdcard]):
      with patch.object(mgr, '_is_mounted', return_value=True):
        with patch('shutil.disk_usage', return_value=MagicMock(free=1024**3, total=32*1024**3)):
          # First call - should cache
          root1 = mgr.get_storage_root()
          assert root1 == fake_sdcard

          # Second call immediately - should use cache
          root2 = mgr.get_storage_root()
          assert root2 == fake_sdcard
          assert mgr._cached_root == fake_sdcard

          # Wait for cache expiration
          time.sleep(0.2)

          # Third call - cache expired, should re-check
          root3 = mgr.get_storage_root()
          assert root3 == fake_sdcard

  def test_force_refresh(self, tmp_path):
    """Test force_refresh bypasses cache."""
    mgr = RK3588StorageManager()

    # Set up cache
    mgr._cached_root = FALLBACK_STORAGE
    mgr._cached_is_sdcard = False
    mgr._last_check_time = time.time()

    fake_sdcard = tmp_path / "sdcard"
    fake_sdcard.mkdir()

    with patch('openpilot.common.hardware.rk3588.storage.SD_CARD_MOUNT_POINTS', [fake_sdcard]):
      with patch.object(mgr, '_is_mounted', return_value=True):
        with patch('shutil.disk_usage', return_value=MagicMock(free=1024**3, total=32*1024**3)):
          # Force refresh should bypass cache
          root = mgr.get_storage_root(force_refresh=True)

    assert root == fake_sdcard
    assert mgr._cached_root == fake_sdcard

  def test_get_storage_stats(self, tmp_path):
    """Test storage statistics retrieval."""
    mgr = RK3588StorageManager()

    with patch.object(mgr, 'get_storage_root', return_value=tmp_path):
      with patch('shutil.disk_usage') as mock_usage:
        mock_usage.return_value = MagicMock(
          total=32*1024**3,
          used=8*1024**3,
          free=24*1024**3
        )

        total, used, free = mgr.get_storage_stats()

    assert total == 32*1024**3
    assert used == 8*1024**3
    assert free == 24*1024**3

  def test_get_storage_info(self, tmp_path):
    """Test detailed storage information."""
    mgr = RK3588StorageManager()

    with patch.object(mgr, 'get_storage_root', return_value=tmp_path):
      with patch.object(mgr, 'is_using_sdcard', return_value=True):
        with patch('shutil.disk_usage') as mock_usage:
          mock_usage.return_value = MagicMock(
            total=32*1024**3,
            used=8*1024**3,
            free=24*1024**3
          )

          info = mgr.get_storage_info()

    assert info['path'] == str(tmp_path)
    assert info['type'] == 'sdcard'
    assert info['mounted'] is True
    assert info['writable'] is True
    assert info['total_bytes'] == 32*1024**3
    assert info['used_bytes'] == 8*1024**3
    assert info['free_bytes'] == 24*1024**3
    assert info['free_gb'] == pytest.approx(24.0, rel=0.1)
    assert info['usage_percent'] == pytest.approx(25.0, rel=0.1)

  def test_ensure_directory(self, tmp_path):
    """Test directory creation."""
    mgr = RK3588StorageManager()

    with patch.object(mgr, 'get_storage_root', return_value=tmp_path):
      log_dir = mgr.ensure_directory("logs")

    assert log_dir == tmp_path / "logs"
    assert log_dir.exists()
    assert log_dir.is_dir()

  def test_ensure_directory_nested(self, tmp_path):
    """Test nested directory creation."""
    mgr = RK3588StorageManager()

    with patch.object(mgr, 'get_storage_root', return_value=tmp_path):
      nested_dir = mgr.ensure_directory("logs/crashes/2024")

    assert nested_dir == tmp_path / "logs/crashes/2024"
    assert nested_dir.exists()
    assert nested_dir.is_dir()

  def test_get_directory(self, tmp_path):
    """Test get_directory returns path without creating it."""
    mgr = RK3588StorageManager()

    with patch.object(mgr, 'get_storage_root', return_value=tmp_path):
      logs_dir = mgr.get_directory("logs")

    assert logs_dir == tmp_path / "logs"
    # Should NOT create the directory
    assert not logs_dir.exists()

  def test_clear_cache(self):
    """Test cache clearing."""
    mgr = RK3588StorageManager()

    # Set up cache
    mgr._cached_root = FALLBACK_STORAGE
    mgr._cached_is_sdcard = False
    mgr._last_check_time = time.time()

    mgr.clear_cache()

    assert mgr._cached_root is None
    assert mgr._cached_is_sdcard is None
    assert mgr._last_check_time == 0.0


class TestConvenienceFunctions:
  """Test suite for module-level convenience functions."""

  def test_get_storage_manager_singleton(self):
    """Test get_storage_manager returns singleton."""
    mgr1 = get_storage_manager()
    mgr2 = get_storage_manager()

    assert mgr1 is mgr2

  def test_get_storage_root_convenience(self, tmp_path):
    """Test get_storage_root convenience function."""
    with patch.object(RK3588StorageManager, 'get_storage_root', return_value=tmp_path):
      root = get_storage_root()

    assert root == tmp_path

  def test_is_using_sdcard_convenience(self):
    """Test is_using_sdcard convenience function."""
    with patch.object(RK3588StorageManager, 'is_using_sdcard', return_value=True):
      assert is_using_sdcard() is True

  def test_get_storage_stats_convenience(self):
    """Test get_storage_stats convenience function."""
    expected = (32*1024**3, 8*1024**3, 24*1024**3)
    with patch.object(RK3588StorageManager, 'get_storage_stats', return_value=expected):
      stats = get_storage_stats()

    assert stats == expected

  def test_get_storage_info_convenience(self):
    """Test get_storage_info convenience function."""
    expected = {'path': '/mnt/sdcard', 'type': 'sdcard'}
    with patch.object(RK3588StorageManager, 'get_storage_info', return_value=expected):
      info = get_storage_info()

    assert info == expected

  def test_ensure_directory_convenience(self, tmp_path):
    """Test ensure_directory convenience function."""
    with patch.object(RK3588StorageManager, 'ensure_directory', return_value=tmp_path / "logs"):
      result = ensure_directory("logs")

    assert result == tmp_path / "logs"

  def test_get_directory_convenience(self, tmp_path):
    """Test get_directory convenience function."""
    with patch.object(RK3588StorageManager, 'get_directory', return_value=tmp_path / "logs"):
      result = get_directory("logs")

    assert result == tmp_path / "logs"


class TestSDCardMountPoints:
  """Test SD card mount point detection."""

  def test_sd_card_mount_points_defined(self):
    """Test SD_CARD_MOUNT_POINTS constant is defined."""
    assert len(SD_CARD_MOUNT_POINTS) > 0
    assert all(isinstance(p, Path) for p in SD_CARD_MOUNT_POINTS)

  def test_fallback_storage_defined(self):
    """Test FALLBACK_STORAGE constant is defined."""
    assert FALLBACK_STORAGE == Path("/data")

  def test_min_free_space_defined(self):
    """Test MIN_FREE_SPACE_BYTES constant is defined."""
    assert MIN_FREE_SPACE_BYTES == 500 * 1024 * 1024  # 500 MB


class TestIntegration:
  """Integration tests for storage manager."""

  def test_full_sd_card_detection_flow(self, tmp_path):
    """Test complete SD card detection and usage flow."""
    mgr = RK3588StorageManager()

    # Create fake SD card
    fake_sdcard = tmp_path / "sdcard"
    fake_sdcard.mkdir()

    with patch('openpilot.common.hardware.rk3588.storage.SD_CARD_MOUNT_POINTS', [fake_sdcard]):
      with patch.object(mgr, '_is_mounted', return_value=True):
        with patch('shutil.disk_usage', return_value=MagicMock(free=10*1024**3, total=32*1024**3)):
          # Get storage root
          root = mgr.get_storage_root()
          assert root == fake_sdcard
          assert mgr.is_using_sdcard() is True

          # Create directory
          logs_dir = mgr.ensure_directory("logs")
          assert logs_dir.exists()
          assert str(logs_dir).startswith(str(fake_sdcard))

          # Get stats
          total, used, free = mgr.get_storage_stats()
          assert free == 10*1024**3

  def test_hot_swap_simulation(self, tmp_path):
    """Test SD card hot-swap behavior."""
    mgr = RK3588StorageManager()
    mgr._check_interval = 0.1  # Fast re-check for testing

    # Start with no SD card
    with patch.object(mgr, '_find_sd_card', return_value=None):
      root1 = mgr.get_storage_root()
      assert root1 == FALLBACK_STORAGE

    # Wait for cache expiration
    time.sleep(0.2)

    # Insert SD card
    fake_sdcard = tmp_path / "sdcard"
    fake_sdcard.mkdir()

    with patch('openpilot.common.hardware.rk3588.storage.SD_CARD_MOUNT_POINTS', [fake_sdcard]):
      with patch.object(mgr, '_is_mounted', return_value=True):
        with patch('shutil.disk_usage', return_value=MagicMock(free=1024**3, total=32*1024**3)):
          root2 = mgr.get_storage_root()

    assert root2 == fake_sdcard
    assert mgr.is_using_sdcard() is True


if __name__ == "__main__":
  pytest.main([__file__, "-v"])
