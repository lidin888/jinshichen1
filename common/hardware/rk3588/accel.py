"""RK3588 Hardware Acceleration — Backward Compatibility Exports.

DEPRECATED: Import directly from the specific modules instead:
    from openpilot.common.hardware.rk3588.rga import resize, resize_letterbox
    from openpilot.common.hardware.rk3588.npu import RKNNRuntime

This file re-exports from the new module structure for backward compatibility.
"""

from openpilot.common.hardware.rk3588.rga import (
  resize as rga_resize,
  resize_letterbox,
  crop_and_resize as rga_resize_region,
)


# Deprecated wrappers for removed functions
def rga_resize_for_yolo(src, size=640):
  """DEPRECATED: Use resize_letterbox directly."""
  return resize_letterbox(src, size, size)


def rga_resize_for_depth(src, size=(518, 518)):
  """DEPRECATED: Use resize directly."""
  return rga_resize(src, size[0], size[1])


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
  raise NotImplementedError("MPPEncoderBackend not yet implemented. Use ffmpeg-rockchim or MPP directly for now.")


class MppNotAvailable(Exception):
  """Raised when MPP encoder hardware is not available."""


__all__ = [
  'rga_resize',
  'rga_resize_for_yolo',
  'rga_resize_for_depth',
  'rga_resize_region',
  'RGABackend',
  'MPPEncoderBackend',
  'MppNotAvailable',
]
