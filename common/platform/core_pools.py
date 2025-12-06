"""
Platform-aware CPU core pool helpers.

These wrappers keep affinity selection in one place so SoC-specific
core layouts can be handled without touching each daemon.
"""

from __future__ import annotations

import os
from typing import Optional

from common.realtime import resolve_core_pool


def select_platform_core_pool(env_var: Optional[str] = None, default: str = "little", platform: Optional[str] = None) -> list[int]:
  """
  Select a core pool for the current platform.

  Args:
    env_var: Optional env var name to override pool (e.g., "VOICE_CORE_POOL")
    default: Default pool name ("little", "big", "all", or "0,1,2")
    platform: Reserved for future platform-specific branching (rk3588 today)
  """
  pool = os.getenv(env_var) if env_var else None
  return resolve_core_pool(pool, default)

