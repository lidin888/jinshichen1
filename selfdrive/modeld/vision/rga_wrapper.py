#!/usr/bin/env python3
"""RGA (Rockchip Graphics Accelerator) wrapper for zero-copy image processing.

Based on lubancat patterns: importbuffer_fd() → wrapbuffer_handle() → improcess()
"""

import ctypes
import os
import numpy as np
import cv2
from typing import Tuple, Union, Optional

# im2d API constants (from im2d.h)
IM_STATUS_SUCCESS = 0
IM_STATUS_NOERROR = 0

# RGA sync modes
IM_SYNC = 0x01
IM_ASYNC = 0x00

# RGA formats (from rga.h)
RK_FORMAT_RGBA_8888 = 0x0
RK_FORMAT_RGBX_8888 = 0x1
RK_FORMAT_RGB_888 = 0x2
RK_FORMAT_BGRA_8888 = 0x3
RK_FORMAT_BGR_888 = 0x4
RK_FORMAT_RGB_565 = 0x5
RK_FORMAT_YCbCr_420_SP = 0xE  # NV12
RK_FORMAT_YCrCb_420_SP = 0xF  # NV21
RK_FORMAT_YCbCr_422_SP = 0x10
RK_FORMAT_YCrCb_422_SP = 0x11


class im_handle_param_t(ctypes.Structure):
  """Handle parameter structure for importbuffer_fd"""

  _fields_ = [
    ("width", ctypes.c_int),
    ("height", ctypes.c_int),
    ("format", ctypes.c_int),
  ]


class rga_buffer_t(ctypes.Structure):
  """RGA buffer structure (simplified, matches librga)"""

  _fields_ = [
    ("vir_addr", ctypes.c_void_p),
    ("phy_addr", ctypes.c_void_p),
    ("fd", ctypes.c_int),
    ("width", ctypes.c_int),
    ("height", ctypes.c_int),
    ("wstride", ctypes.c_int),
    ("hstride", ctypes.c_int),
    ("format", ctypes.c_int),
    ("color_space_mode", ctypes.c_int),
    ("global_alpha", ctypes.c_int),
    ("rd_mode", ctypes.c_int),
    ("handle", ctypes.c_int),
  ]


class im_rect(ctypes.Structure):
  """Rectangle structure for crop/offset"""

  _fields_ = [
    ("x", ctypes.c_int),
    ("y", ctypes.c_int),
    ("width", ctypes.c_int),
    ("height", ctypes.c_int),
  ]


class RGA:
  """RGA accelerator wrapper with zero-copy DMA-BUF support."""

  def __init__(self):
    self.librga = None
    self.available = False
    self._handles = []  # Track allocated handles for cleanup

    # Try to load librga
    possible_paths = [
      "librga.so",
      "/usr/lib/librga.so",
      "/usr/lib/aarch64-linux-gnu/librga.so",
      "/usr/local/lib/librga.so",
      # Lubancat bundled version
      os.path.expanduser("~/lubancat/lubancat_ai_manual_code/example/3rdparty/librga/Linux/aarch64/librga.so"),
    ]

    for path in possible_paths:
      try:
        self.librga = ctypes.CDLL(path)
        self.available = True
        print(f"✅ Loaded librga from {path}")
        break
      except OSError:
        continue

    if not self.available:
      print("⚠️ librga not found, using OpenCV fallback")
      return

    self._setup_functions()

  def _setup_functions(self):
    """Setup librga function signatures"""
    # importbuffer_fd - import DMA-BUF fd as handle
    # rga_buffer_handle_t importbuffer_fd(int fd, im_handle_param_t *param)
    self.librga.importbuffer_fd.argtypes = [ctypes.c_int, ctypes.POINTER(im_handle_param_t)]
    self.librga.importbuffer_fd.restype = ctypes.c_int  # rga_buffer_handle_t

    # wrapbuffer_handle - wrap handle as rga_buffer_t
    # rga_buffer_t wrapbuffer_handle(rga_buffer_handle_t handle, int width, int height, int format, int wstride, int hstride)
    self.librga.wrapbuffer_handle.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
    self.librga.wrapbuffer_handle.restype = rga_buffer_t

    # wrapbuffer_virtualaddr - wrap virtual address as rga_buffer_t
    self.librga.wrapbuffer_virtualaddr.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int]
    self.librga.wrapbuffer_virtualaddr.restype = rga_buffer_t

    # releasebuffer_handle - release imported handle
    self.librga.releasebuffer_handle.argtypes = [ctypes.c_int]
    self.librga.releasebuffer_handle.restype = ctypes.c_int

    # improcess - main processing function
    self.librga.improcess.argtypes = [rga_buffer_t, rga_buffer_t, rga_buffer_t, im_rect, im_rect, im_rect, ctypes.c_int]
    self.librga.improcess.restype = ctypes.c_int

    # imfill - fill rectangle with color
    self.librga.imfill.argtypes = [rga_buffer_t, im_rect, ctypes.c_int]
    self.librga.imfill.restype = ctypes.c_int

    # imStrError - get error string
    try:
      self.librga.imStrError.argtypes = [ctypes.c_int]
      self.librga.imStrError.restype = ctypes.c_char_p
    except AttributeError:
      pass  # Optional

  def _get_format(self, channels: int, bgr: bool = True) -> int:
    """Get RGA format from channel count"""
    if channels == 3:
      return RK_FORMAT_BGR_888 if bgr else RK_FORMAT_RGB_888
    elif channels == 4:
      return RK_FORMAT_BGRA_8888 if bgr else RK_FORMAT_RGBA_8888
    elif channels == 1:
      return RK_FORMAT_YCbCr_420_SP  # Assume grayscale as Y plane
    return RK_FORMAT_RGB_888

  def import_fd(self, fd: int, width: int, height: int, fmt: int = RK_FORMAT_YCbCr_420_SP) -> int:
    """Import DMA-BUF file descriptor as RGA handle.

    Args:
      fd: DMA-BUF file descriptor
      width: Image width
      height: Image height
      fmt: RGA format (default NV12)

    Returns:
      handle: RGA buffer handle (must be released with release_handle)
    """
    if not self.available:
      raise RuntimeError("librga not available")

    param = im_handle_param_t(width=width, height=height, format=fmt)
    handle = self.librga.importbuffer_fd(fd, ctypes.byref(param))

    if handle <= 0:
      raise RuntimeError(f"Failed to import fd {fd} as RGA handle")

    self._handles.append(handle)
    return handle

  def release_handle(self, handle: int):
    """Release an imported RGA handle."""
    if not self.available or handle <= 0:
      return

    self.librga.releasebuffer_handle(handle)
    if handle in self._handles:
      self._handles.remove(handle)

  def wrap_handle(self, handle: int, width: int, height: int, fmt: int, wstride: Optional[int] = None, hstride: Optional[int] = None) -> rga_buffer_t:
    """Wrap RGA handle as buffer structure."""
    if wstride is None:
      wstride = width
    if hstride is None:
      hstride = height
    return self.librga.wrapbuffer_handle(handle, width, height, fmt, wstride, hstride)

  def wrap_virtualaddr(self, addr: int, width: int, height: int, fmt: int, wstride: Optional[int] = None, hstride: Optional[int] = None) -> rga_buffer_t:
    """Wrap virtual address as buffer structure."""
    if wstride is None:
      wstride = width
    if hstride is None:
      hstride = height
    return self.librga.wrapbuffer_virtualaddr(ctypes.c_void_p(addr), width, height, fmt, wstride, hstride)

  def fill(self, dst: rga_buffer_t, rect: im_rect, color: int) -> int:
    """Fill rectangle with solid color."""
    return self.librga.imfill(dst, rect, color)

  def process(self, src: rga_buffer_t, dst: rga_buffer_t, src_rect: im_rect, dst_rect: im_rect, sync: bool = True) -> int:
    """Execute RGA processing (resize/convert/rotate).

    Args:
      src: Source buffer
      dst: Destination buffer
      src_rect: Source crop rectangle
      dst_rect: Destination offset/size rectangle
      sync: If True, wait for completion

    Returns:
      status: IM_STATUS_SUCCESS on success
    """
    mode = IM_SYNC if sync else IM_ASYNC
    pat = rga_buffer_t()  # Empty pattern
    prect = im_rect()  # Empty pattern rect
    return self.librga.improcess(src, dst, pat, src_rect, dst_rect, prect, mode)

  def letterbox(
    self,
    src_data: Union[np.ndarray, int],
    src_shape: Tuple[int, int],
    dst_data: Union[np.ndarray, int],
    dst_shape: Tuple[int, int],
    src_format: int = RK_FORMAT_BGR_888,
    dst_format: int = RK_FORMAT_RGB_888,
    color: Tuple[int, int, int] = (114, 114, 114),
  ) -> Tuple[float, Tuple[int, int]]:
    """Letterbox resize with RGA zero-copy or OpenCV fallback.

    Args:
      src_data: Source numpy array or DMA-BUF fd
      src_shape: (height, width) of source
      dst_data: Destination numpy array or DMA-BUF fd
      dst_shape: (height, width) of destination
      src_format: RGA format of source (default BGR)
      dst_format: RGA format of destination (default RGB)
      color: Background fill color (R, G, B)

    Returns:
      (scale, (pad_x, pad_y))
    """
    src_h, src_w = src_shape
    dst_h, dst_w = dst_shape

    # Calculate letterbox parameters
    scale = min(dst_w / src_w, dst_h / src_h)
    new_w = int(round(src_w * scale))
    new_h = int(round(src_h * scale))
    # Align to 4 pixels for RGA
    new_w = new_w - (new_w % 4) if new_w % 4 != 0 else new_w
    new_h = new_h - (new_h % 2) if new_h % 2 != 0 else new_h

    dw = (dst_w - new_w) // 2
    dh = (dst_h - new_h) // 2

    if self.available:
      try:
        return self._rga_letterbox_zerocopy(src_data, src_w, src_h, src_format, dst_data, dst_w, dst_h, dst_format, new_w, new_h, dw, dh, color)
      except Exception as e:
        print(f"⚠️ RGA letterbox failed: {e}, falling back to OpenCV")

    # OpenCV fallback
    if isinstance(src_data, int) or isinstance(dst_data, int):
      raise ValueError("OpenCV fallback cannot handle DMA-BUF fds")

    self._cv2_letterbox(src_data, dst_data, (new_w, new_h), (dw, dh), color)
    return scale, (dw, dh)

  def _rga_letterbox_zerocopy(self, src_data, src_w, src_h, src_fmt, dst_data, dst_w, dst_h, dst_fmt, new_w, new_h, dw, dh, color):
    """RGA letterbox with zero-copy DMA-BUF support."""
    src_handle = 0
    dst_handle = 0

    try:
      # Setup source buffer
      if isinstance(src_data, int):
        src_handle = self.import_fd(src_data, src_w, src_h, src_fmt)
        rga_src = self.wrap_handle(src_handle, src_w, src_h, src_fmt)
      else:
        addr = src_data.ctypes.data_as(ctypes.c_void_p).value
        channels = src_data.shape[2] if len(src_data.shape) > 2 else 1
        src_fmt = self._get_format(channels)
        rga_src = self.wrap_virtualaddr(addr, src_w, src_h, src_fmt)

      # Setup destination buffer
      if isinstance(dst_data, int):
        dst_handle = self.import_fd(dst_data, dst_w, dst_h, dst_fmt)
        rga_dst = self.wrap_handle(dst_handle, dst_w, dst_h, dst_fmt)
      else:
        addr = dst_data.ctypes.data_as(ctypes.c_void_p).value
        channels = dst_data.shape[2] if len(dst_data.shape) > 2 else 1
        dst_fmt = self._get_format(channels, bgr=False)  # Output usually RGB
        rga_dst = self.wrap_virtualaddr(addr, dst_w, dst_h, dst_fmt)

      # Fill background if padding needed
      if dw > 0 or dh > 0:
        fill_color = (color[0] << 24) | (color[1] << 16) | (color[2] << 8) | 0xFF
        fill_rect = im_rect(0, 0, dst_w, dst_h)
        ret = self.fill(rga_dst, fill_rect, fill_color)
        if ret < 0:
          # Fallback: fill via numpy if possible
          if not isinstance(dst_data, int):
            dst_data[:] = color

      # Resize into letterbox position
      src_rect = im_rect(0, 0, src_w, src_h)
      dst_rect = im_rect(dw, dh, new_w, new_h)

      ret = self.process(rga_src, rga_dst, src_rect, dst_rect, sync=True)

      if ret != IM_STATUS_SUCCESS:
        raise RuntimeError(f"improcess failed with status {ret}")

      scale = min(dst_w / src_w, dst_h / src_h)
      return scale, (dw, dh)

    finally:
      # Cleanup handles
      if src_handle > 0:
        self.release_handle(src_handle)
      if dst_handle > 0:
        self.release_handle(dst_handle)

  def resize(
    self,
    src_data: Union[np.ndarray, int],
    src_shape: Tuple[int, int],
    dst_data: Union[np.ndarray, int],
    dst_shape: Tuple[int, int],
  ) -> None:
    """Simple resize (no letterbox padding)."""
    self.letterbox(src_data, src_shape, dst_data, dst_shape, color=(0, 0, 0))

  def _cv2_letterbox(self, src, dst, new_size, pad, color):
    """OpenCV letterbox fallback."""
    new_w, new_h = new_size
    dw, dh = pad

    dst[:] = color
    resized = cv2.resize(src, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
    dst[dh : dh + new_h, dw : dw + new_w] = resized

  def __del__(self):
    """Cleanup any remaining handles."""
    for handle in self._handles[:]:
      try:
        self.release_handle(handle)
      except Exception:
        pass


# Module-level singleton
_rga_instance: Optional[RGA] = None


def get_rga() -> RGA:
  """Get or create singleton RGA instance."""
  global _rga_instance
  if _rga_instance is None:
    _rga_instance = RGA()
  return _rga_instance
