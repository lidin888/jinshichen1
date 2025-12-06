from __future__ import annotations

from typing import cast

from openpilot.system.hardware.base import HardwareBase
from openpilot.common.hardware.rk3588.hardware import RK3588Hardware


def _is_rk3588() -> bool:
    """Best-effort detection of RK3588 hardware via device tree."""
    try:
        with open('/proc/device-tree/compatible') as f:
            return 'rk3588' in f.read()
    except OSError:
        return False


# RK3588 is now the canonical deployment target. Keep a detected flag around
# to aid diagnostics, but default to True to ensure host-based tooling keeps
# working even when the device tree is unavailable (e.g. during CI or desktop
# development).
RK3588_DETECTED = _is_rk3588()
RK3588 = True
PC = not RK3588_DETECTED

HARDWARE = cast(HardwareBase, RK3588Hardware(detected=RK3588_DETECTED))

__all__ = [
    'HARDWARE',
    'RK3588',
    'RK3588_DETECTED',
    'PC',
]
