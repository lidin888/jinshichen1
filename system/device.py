"""Local device identity helpers for the RK3588 port."""
from __future__ import annotations

from openpilot.common.params import Params
from openpilot.system.hardware import HARDWARE

_DONGLE_PARAM = "DongleId"


def ensure_device_id() -> str:
  """Ensure a stable device identifier is stored in params."""
  params = Params()
  dongle_id = params.get(_DONGLE_PARAM)
  if dongle_id:
    return dongle_id

  serial = HARDWARE.get_serial() or "unknown"
  dongle_id = f"rk3588-{serial}"
  params.put(_DONGLE_PARAM, dongle_id)
  return dongle_id


def get_device_id() -> str:
  return ensure_device_id()


def is_registered_device() -> bool:
  # Local deployments are always considered registered once an ID is stored.
  return bool(ensure_device_id())
