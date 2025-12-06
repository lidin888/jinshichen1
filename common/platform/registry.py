"""
Platform registry entry point.

Selects a platform-specific config object to provide:
- core pools (affinity defaults)
- camera defaults (nodes, formats)
- audio defaults (sinks/sources)
- accelerator IDs and model allocation hints
- platform IDs (dongle prefix, etc.)
"""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Any

from common.platform.rk3588.config import RK3588PlatformConfig
from common.platform.rk3688.config import RK3688PlatformConfig

# Map platform name -> config class
_PLATFORMS = {
  "rk3588": RK3588PlatformConfig,
  "rk3688": RK3688PlatformConfig,  # stub, placeholder values
}

DEFAULT_PLATFORM = "rk3588"
ENV_PLATFORM = "EP_PLATFORM"


@lru_cache()
def get_platform_name() -> str:
  raw = os.getenv(ENV_PLATFORM)
  return (raw or DEFAULT_PLATFORM).strip().lower() or DEFAULT_PLATFORM


@lru_cache()
def get_platform() -> Any:
  name = get_platform_name()
  cfg_cls = _PLATFORMS.get(name)
  if cfg_cls is None:
    cfg_cls = _PLATFORMS[DEFAULT_PLATFORM]
  return cfg_cls()
