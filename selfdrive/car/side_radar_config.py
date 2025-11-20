from __future__ import annotations

import os
from dataclasses import dataclass

from openpilot.common.params import Params

# Persistent keys
EP_SIDE_RADAR_ENABLED = "EPSideRadarEnabled"
EP_SIDE_RADAR_LEFT_BUS = "EPSideRadarLeftBus"
EP_SIDE_RADAR_RIGHT_BUS = "EPSideRadarRightBus"
EP_SIDE_HARDWARE_SWAP = "EPSideHardwareSwap"


@dataclass
class SideRadarConfig:
  enabled: bool
  left_bus: int
  right_bus: int

  @classmethod
  def load(cls) -> "SideRadarConfig":
    """Load side radar configuration from params/env. Placeholder for future CAN decoding."""
    params = Params()

    env_enabled = os.getenv("USE_SIDE_RADAR")
    enabled = params.get_bool(EP_SIDE_RADAR_ENABLED) if env_enabled is None else env_enabled != "0"

    def _get_bus(key: str, env_key: str, default: int) -> int:
      env_val = os.getenv(env_key)
      if env_val is not None:
        try:
          return int(env_val)
        except ValueError:
          pass
      try:
        return int(params.get(key, return_default=True) or default)
      except Exception:
        return default

    left_bus = _get_bus(EP_SIDE_RADAR_LEFT_BUS, "SIDE_RADAR_LEFT_BUS", 2)
    right_bus = _get_bus(EP_SIDE_RADAR_RIGHT_BUS, "SIDE_RADAR_RIGHT_BUS", 3)

    swap = os.getenv("SIDE_HARDWARE_SWAP", os.getenv("SIDE_RADAR_SWAP"))
    swap_flag = params.get_bool(EP_SIDE_HARDWARE_SWAP) if swap is None else swap != "0"
    if swap_flag:
      left_bus, right_bus = right_bus, left_bus

    return cls(enabled=enabled, left_bus=left_bus, right_bus=right_bus)
