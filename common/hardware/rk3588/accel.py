"""RK3588 Hardware Acceleration — Backward Compatibility Exports.

DEPRECATED: Import directly from the specific modules instead:
    from openpilot.common.hardware.rk3588.rga import resize, resize_letterbox
    from openpilot.common.hardware.rk3588.npu import RKNNRuntime

This file re-exports from the new module structure for backward compatibility.
"""

from openpilot.common.hardware.rk3588.rga import (
  resize as rga_resize,
  resize_for_yolo as rga_resize_for_yolo,
  resize_for_depth as rga_resize_for_depth,
  crop_and_resize as rga_resize_region,
  is_hardware_available,
)


def RGABackend():
  """DEPRECATED: RGABackend class removed.

  Use stateless functions instead:
      from openpilot.common.hardware.rk3588.rga import resize
      resized = resize(image, 640, 640)
  """
  raise NotImplementedError(
    "RGABackend class removed. Use stateless functions instead:\n  from openpilot.common.hardware.rk3588.rga import resize\n  resized = resize(image, 640, 640)"
  )


def MPPEncoderBackend():
  """DEPRECATED: MPP encoder not yet implemented.

  Future: Will be available in openpilot.common.hardware.rk3588.mpp
  """
  raise NotImplementedError("MPPEncoderBackend not yet implemented. Use ffmpeg-rockchip or MPP directly for now.")


class MppNotAvailable(Exception):
  """Raised when MPP encoder hardware is not available.

  This can happen when:
  - Running on non-RK3588 platform
  - MPP drivers not loaded
  - All encoder slots already reserved
  """


__all__ = [
  'rga_resize',
  'rga_resize_for_yolo',
  'rga_resize_for_depth',
  'rga_resize_region',
  'is_hardware_available',
  'RGABackend',
  'MPPEncoderBackend',
  'MppNotAvailable',
]
