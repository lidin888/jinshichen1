import os
from typing import cast

from openpilot.system.hardware.base import HardwareBase
from openpilot.system.hardware.tici.hardware import Tici
from openpilot.system.hardware.pc.hardware import Pc

def _is_rk3588():
    """Detect RK3588 platform using verified lubancat method"""
    try:
        with open('/proc/device-tree/compatible') as f:
            return 'rk3588' in f.read()
    except:
        return False

TICI = os.path.isfile('/TICI')
AGNOS = os.path.isfile('/AGNOS')
RK3588 = _is_rk3588()
PC = not TICI and not RK3588


if TICI:
    HARDWARE = cast(HardwareBase, Tici())
elif RK3588:
    from openpilot.system.hardware.rk3588.hardware import RK3588Hardware
    HARDWARE = cast(HardwareBase, RK3588Hardware())
else:
    HARDWARE = cast(HardwareBase, Pc())
