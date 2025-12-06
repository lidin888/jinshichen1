"""
Platform-aware acceleration helpers (RGA/MPP).

For RK3588/RK3688 platforms, reuse the shared RGA/MPP implementations.
Other platforms can override here when different accelerators are used.
"""

from __future__ import annotations

from typing import Any

from common.platform.registry import get_platform
from openpilot.common.mpp_pool import get_mpp_pool as _get_mpp_pool, MppNotAvailable
from openpilot.common.rga_interface import get_rga_pool as _get_rga_pool


def _is_rk3x() -> bool:
  name = get_platform().name
  return name.startswith("rk3")


def get_rga_pool(*args: Any, **kwargs: Any):
  """Return RGA pool for platforms that support it (RK3588/RK3688)."""
  if _is_rk3x():
    return _get_rga_pool(*args, **kwargs)
  raise NotImplementedError("RGA pool not available on this platform")


def get_mpp_pool():
  """Return MPP encoder pool for platforms that support it (RK3588/RK3688)."""
  if _is_rk3x():
    return _get_mpp_pool()
  raise MppNotAvailable("MPP pool not available on this platform")
