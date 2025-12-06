"""RK3588 Camera HAL - Hardware Abstraction Layer for camera management.

This module provides a unified interface for camera operations on RK3588 platform,
consolidating V4L2 implementations and providing clean abstractions for CSI and USB cameras.
"""

from openpilot.common.hardware.rk3588.camera.v4l2 import (
    V4L2Camera,
    V4L2Buffer,
    V4L2Config,
    DMABufManager,
)
from openpilot.common.hardware.rk3588.camera.csi import (
    CSICamera,
    OX03C10Camera,
    IMX415Camera,
)
from openpilot.common.hardware.rk3588.camera.usb import (
    USBCamera,
    UVCCamera,
)
from openpilot.common.hardware.rk3588.camera.exposure import (
    ExposureController,
    AutoExposure,
)

__all__ = [
    # V4L2 core interfaces
    'V4L2Camera',
    'V4L2Buffer', 
    'V4L2Config',
    'DMABufManager',
    
    # Camera types
    'CSICamera',
    'OX03C10Camera',
    'IMX415Camera',
    'USBCamera',
    'UVCCamera',
    
    # Exposure control
    'ExposureController',
    'AutoExposure',
]