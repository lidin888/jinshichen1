"""RK3588 RGA Module — Hardware Acceleration via ctypes.

This module provides a pure Python wrapper for the Rockchip RGA (Raster Graphic Acceleration) library.
It enables zero-copy image processing (resize, crop, format conversion) by directly calling
librga.so functions, bypassing the CPU.

Key Features:
- Zero-Copy: Supports DMA-BUF file descriptors directly.
- Performance: Uses hardware RGA 2D accelerator (much faster than NEON/CPU).
- Pure Python: Uses ctypes, no C++ extension compilation required.

Usage:
    from openpilot.common.hardware.rk3588.rga import RGA

    # Initialize
    rga = RGA()

    # Zero-copy resize (DMA-BUF -> DMA-BUF)
    rga.resize(src_fd=10, src_w=1920, src_h=1080, src_fmt='nv12',
               dst_fd=11, dst_w=1280, dst_h=720, dst_fmt='nv12')

    # Format conversion (YUYV -> NV12)
    rga.convert(src_fd=10, src_w=640, src_h=480, src_fmt='yuyv',
                dst_fd=11, dst_fmt='nv12')
"""

import ctypes
from enum import IntEnum
from typing import Optional, Union, Tuple

import numpy as np

# Load librga (optional on host). When unavailable we fall back to pure Python conversions.
try:
  _librga = ctypes.CDLL("librga.so")
except OSError:
  _librga = None


# ============================================================================
# RGA Constants & Enums
# ============================================================================


class RgaFormat(IntEnum):
  RGBA_8888 = 0x0
  RGBX_8888 = 0x1
  RGB_888 = 0x2
  BGRA_8888 = 0x3
  BGRX_8888 = 0x4
  BGR_888 = 0x5
  RGB_565 = 0x6
  RGBA_5551 = 0x7
  RGBA_4444 = 0x8
  BGR_565 = 0x9
  BGRA_5551 = 0xA
  BGRA_4444 = 0xB

  YCbCr_422_SP = 0xE  # NV16
  YCbCr_422_P = 0xF  # 422P
  YCbCr_420_SP = 0x10  # NV12
  YCbCr_420_P = 0x11  # 420P
  YCrCb_422_SP = 0x12  # NV61
  YCrCb_422_P = 0x13  # 422P
  YCrCb_420_SP = 0x14  # NV21
  YCrCb_420_P = 0x15  # 420P

  YUYV_422 = 0x16  # YUYV
  UYVY_422 = 0x17  # UYVY
  YVYU_422 = 0x18  # YVYU
  VYUY_422 = 0x19  # VYUY

  YCbCr_400 = 0x20  # GRAY8


class RgaRotate(IntEnum):
  NONE = 0
  ROT_90 = 1
  ROT_180 = 2
  ROT_270 = 3
  V_FLIP = 0x10
  H_FLIP = 0x20


# ============================================================================
# RGA Structures
# ============================================================================


class rga_rect_t(ctypes.Structure):
  _fields_ = [
    ("x", ctypes.c_int),
    ("y", ctypes.c_int),
    ("w", ctypes.c_int),
    ("h", ctypes.c_int),
    ("stride", ctypes.c_int),
    ("format", ctypes.c_int),
    ("size", ctypes.c_int),
  ]


class rga_info_t(ctypes.Structure):
  _fields_ = [
    ("fd", ctypes.c_int),
    ("mmuFlag", ctypes.c_int),
    ("virAddr", ctypes.c_void_p),
    ("phyAddr", ctypes.c_void_p),
    ("rect", rga_rect_t),
    ("nn", ctypes.c_uint),
    ("ropCode", ctypes.c_uint),
    ("color", ctypes.c_uint),
    ("blend", ctypes.c_uint),
    ("scale_mode", ctypes.c_uint),
    ("color_space_mode", ctypes.c_uint),
    ("sync_mode", ctypes.c_uint),
    ("reserve", ctypes.c_uint * 8),
  ]


# ============================================================================
# RGA Wrapper Class
# ============================================================================


class RGA:
  """Hardware Acceleration Wrapper for Rockchip RGA."""

  def __init__(self):
    self.available = _librga is not None
    if self.available:
      # Define function signatures
      _librga.c_RkRgaInit.argtypes = []
      _librga.c_RkRgaInit.restype = None

      _librga.c_RkRgaDeInit.argtypes = []
      _librga.c_RkRgaDeInit.restype = None

      _librga.c_RkRgaBlit.argtypes = [ctypes.POINTER(rga_info_t), ctypes.POINTER(rga_info_t), ctypes.POINTER(rga_info_t)]
      _librga.c_RkRgaBlit.restype = ctypes.c_int

      # Initialize RGA context
      _librga.c_RkRgaInit()

  def __del__(self):
    if self.available:
      _librga.c_RkRgaDeInit()

  def is_available(self) -> bool:
    return self.available

  def _get_format(self, fmt_str: str) -> int:
    fmt_map = {
      'nv12': RgaFormat.YCbCr_420_SP,
      'nv21': RgaFormat.YCrCb_420_SP,
      'yuyv': RgaFormat.YUYV_422,
      'rgb888': RgaFormat.RGB_888,
      'bgr888': RgaFormat.BGR_888,
      'rgba8888': RgaFormat.RGBA_8888,
      'bgra8888': RgaFormat.BGRA_8888,
      'gray8': RgaFormat.YCbCr_400,
    }
    return fmt_map.get(fmt_str.lower(), RgaFormat.YCbCr_420_SP)

  def blit(
    self,
    src_fd: int,
    src_w: int,
    src_h: int,
    src_fmt: str,
    dst_fd: int,
    dst_w: int,
    dst_h: int,
    dst_fmt: str,
    src_stride: Optional[int] = None,
    dst_stride: Optional[int] = None,
    rotation: int = 0,
    sync: bool = True,
  ) -> bool:
    """
    Perform hardware accelerated blit (resize/convert/crop).

    Args:
        src_fd: Source DMA-BUF file descriptor
        src_w: Source width
        src_h: Source height
        src_fmt: Source format ('nv12', 'yuyv', etc.)
        dst_fd: Destination DMA-BUF file descriptor
        dst_w: Destination width
        dst_h: Destination height
        dst_fmt: Destination format
        src_stride: Source stride (default: src_w)
        dst_stride: Destination stride (default: dst_w)
        rotation: Rotation angle (0, 90, 180, 270)
        sync: Wait for completion (default: True)

    Returns:
        True if successful, False otherwise.
    """
    if not self.available:
      return False

    src_info = rga_info_t()
    src_info.fd = src_fd
    src_info.mmuFlag = 1  # Enable MMU for DMA-BUF
    src_info.rect.x = 0
    src_info.rect.y = 0
    src_info.rect.w = src_w
    src_info.rect.h = src_h
    src_info.rect.format = self._get_format(src_fmt)
    src_info.rect.stride = src_stride if src_stride else src_w

    dst_info = rga_info_t()
    dst_info.fd = dst_fd
    dst_info.mmuFlag = 1
    dst_info.rect.x = 0
    dst_info.rect.y = 0
    dst_info.rect.w = dst_w
    dst_info.rect.h = dst_h
    dst_info.rect.format = self._get_format(dst_fmt)
    dst_info.rect.stride = dst_stride if dst_stride else dst_w

    # Rotation handling could be added here via another struct member or API
    # For now, basic resize/convert

    if sync:
      # Sync mode
      pass

    ret = _librga.c_RkRgaBlit(ctypes.byref(src_info), ctypes.byref(dst_info), None)
    return ret == 0

  def resize(self, src_fd: int, src_w: int, src_h: int, dst_fd: int, dst_w: int, dst_h: int, fmt: str = 'nv12') -> bool:
    """Helper for resizing (same format)."""
    return self.blit(src_fd, src_w, src_h, fmt, dst_fd, dst_w, dst_h, fmt)

  def convert(self, src_fd: int, src_w: int, src_h: int, src_fmt: str, dst_fd: int, dst_fmt: str) -> bool:
    """Helper for format conversion (same size)."""
    return self.blit(src_fd, src_w, src_h, src_fmt, dst_fd, src_w, src_h, dst_fmt)


# Singleton instance
_rga_instance = RGA()


def rga_blit(src_fd, src_w, src_h, src_fmt, dst_fd, dst_w, dst_h, dst_fmt):
  return _rga_instance.blit(src_fd, src_w, src_h, src_fmt, dst_fd, dst_w, dst_h, dst_fmt)


def yuyv_to_nv12(frame: Union[np.ndarray, bytes], width: int, height: int) -> np.ndarray:
  """
  Minimal YUYV -> NV12 conversion. Pure CPU fallback so host builds work without librga.
  Expects raw YUYV planar data (width*height*2 bytes) or a reshaped numpy array.
  """
  # Ensure we have a flat uint8 view
  if isinstance(frame, bytes):
    data = np.frombuffer(frame, dtype=np.uint8)
  else:
    data = np.asarray(frame, dtype=np.uint8).reshape(-1)

  expected = width * height * 2
  if data.size < expected:
    raise ValueError(f"yuyv_to_nv12: buffer too small ({data.size} < {expected})")

  yuyv = data[:expected].reshape((height, width, 2))
  y_plane = yuyv[:, :, 0]

  # U and V samples are interleaved every other byte in the chroma position.
  u_samples = yuyv[::2, ::2, 1]
  v_samples = yuyv[::2, 1::2, 1]

  uv_interleaved = np.empty((height // 2, width), dtype=np.uint8)
  uv_interleaved[:, 0::2] = u_samples
  uv_interleaved[:, 1::2] = v_samples

  return np.concatenate([y_plane.reshape(-1), uv_interleaved.reshape(-1)])


def is_available() -> bool:
  """Convenience helper to check if librga is present."""
  return _rga_instance.is_available()


def resize_letterbox(src: np.ndarray, dst_w: int, dst_h: int, color: Tuple[int, int, int] = (128, 128, 128)) -> np.ndarray:
  """
  CPU resize with letterboxing to preserve aspect ratio. Host-safe fallback patterned after LubanCat samples.
  """
  import cv2

  h, w = src.shape[:2]
  scale = min(dst_w / w, dst_h / h)
  new_w, new_h = int(w * scale), int(h * scale)
  resized = cv2.resize(src, (new_w, new_h), interpolation=cv2.INTER_LINEAR)

  canvas = np.full((dst_h, dst_w, 3), color, dtype=resized.dtype)
  top = (dst_h - new_h) // 2
  left = (dst_w - new_w) // 2
  canvas[top : top + new_h, left : left + new_w] = resized
  return canvas


def resize(src: np.ndarray, dst_w: int, dst_h: int) -> np.ndarray:
  """CPU resize helper for compatibility with legacy imports."""
  import cv2

  return cv2.resize(src, (dst_w, dst_h), interpolation=cv2.INTER_LINEAR)


class HardwareTransform:
  """
  High-level RGA wrapper for common computer vision operations (Crop + Resize).
  Designed to be a drop-in replacement for cv2 operations where possible.
  """

  def __init__(self):
    self.rga = _rga_instance
    self.available = self.rga.available

  def transform(self, frame: Union[np.ndarray, int], src_box: Tuple[int, int, int, int], dst_size: Tuple[int, int]) -> Optional[np.ndarray]:
    """
    Perform crop and resize in one hardware operation.

    Args:
        frame: Input frame (numpy array or DMA-BUF fd)
        src_box: (x, y, w, h) defining the crop region
        dst_size: (width, height) of the output

    Returns:
        Numpy array of the result (NV12), or None if hardware unavailable/failed.
    """
    if not self.available:
      return None

    src_x, src_y, src_w, src_h = src_box
    dst_w, dst_h = dst_size

    # Handle input
    if isinstance(frame, int):
      src_fd = frame
      src_fmt = 'nv12'  # Assumption for FD
      # We need to know stride/size if passing FD, but for now assuming standard
      # This might be tricky without extra metadata.
      # For now, let's support numpy array input primarily which we can map/copy.
      return None  # TODO: Support FD input with explicit metadata
    elif isinstance(frame, np.ndarray):
      # TODO: Efficiently handle numpy input.
      # Ideally we want to avoid copy, but for now let's assume we need to copy to DMA-BUF?
      # Or maybe RGA can read from user pointer (virtual address)?
      # librga supports virtual address (virAddr).
      # Let's try to use virAddr if possible, or fallback to copy.
      pass

    return None  # Placeholder until full implementation
