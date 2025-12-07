"""RK3588 MPP Module — Hardware Acceleration via ctypes.

This module provides a pure Python wrapper for the Rockchip MPP (Media Process Platform) library.
It enables zero-copy buffer management (DMA-BUF import) and provides the structure for
hardware-accelerated encoding/decoding.

Key Features:
- Zero-Copy: Supports importing DMA-BUF file descriptors into MPP buffers.
- Buffer Management: Allocates and manages MPP buffers.
- Pure Python: Uses ctypes to interface with librockchip_mpp.so.

Usage:
    from openpilot.common.hardware.rk3588.mpp import MPP

    # Initialize
    mpp = MPP()

    # Import DMA-BUF
    mpp_buf = mpp.import_buffer(fd=10, size=1920*1080*3//2)

    # (Future) Encode/Decode using mpp.api pointers
"""

import ctypes
import os
from enum import IntEnum
from typing import Optional

# Load librockchip_mpp
try:
  _libmpp = ctypes.CDLL("librockchip_mpp.so")
except OSError:
  try:
    _libmpp = ctypes.CDLL("librockchip_mpp.so.1")
  except OSError:
    try:
      _libmpp = ctypes.CDLL("libmpp.so")
    except OSError:
      _libmpp = None


def is_available() -> bool:
  """Return True if MPP library is present."""
  return _libmpp is not None

# ============================================================================
# MPP Constants & Enums
# ============================================================================


class MppCtxType(IntEnum):
  MPP_CTX_DEC = 0
  MPP_CTX_ENC = 1


class MppCodingType(IntEnum):
  MPP_VIDEO_CodingUnused = 0
  MPP_VIDEO_CodingAVC = 7  # H.264
  MPP_VIDEO_CodingHEVC = 16  # H.265
  MPP_VIDEO_CodingVP8 = 8
  MPP_VIDEO_CodingVP9 = 18
  MPP_VIDEO_CodingMJPEG = 19


class MppFmt(IntEnum):
  MPP_FMT_YUV420SP = 0x00010000  # NV12
  MPP_FMT_YUV420P = 0x00020000  # I420
  MPP_FMT_YUV422SP = 0x00040000  # NV16
  MPP_FMT_YUV422P = 0x00080000  # 422P


class MppBufferType(IntEnum):
  MPP_BUFFER_TYPE_NORMAL = 0
  MPP_BUFFER_TYPE_ION = 1
  MPP_BUFFER_TYPE_EXT_DMA = 2
  MPP_BUFFER_TYPE_DRM = 3


# ============================================================================
# MPP Structures
# ============================================================================


class MppBufferInfo(ctypes.Structure):
  _fields_ = [
    ("type", ctypes.c_int),
    ("size", ctypes.c_size_t),
    ("ptr", ctypes.c_void_p),
    ("hnd", ctypes.c_void_p),
    ("fd", ctypes.c_int),
    ("index", ctypes.c_int),
    ("offset", ctypes.c_size_t),
  ]


# Opaque pointers
MppCtx = ctypes.c_void_p
MppParam = ctypes.c_void_p
MppBuffer = ctypes.c_void_p
MppBufferGroup = ctypes.c_void_p
MppPacket = ctypes.c_void_p
MppFrame = ctypes.c_void_p


# MppApi struct definition (Partial/Placeholder)
# The full definition requires exact function pointer layout from rk_mpi.h
class MppApi(ctypes.Structure):
  _fields_ = [
    ("size", ctypes.c_uint32),
    ("version", ctypes.c_uint32),
    ("control", ctypes.c_void_p),  # Function pointer
    ("encode_put_frame", ctypes.c_void_p),  # Function pointer
    ("encode_get_packet", ctypes.c_void_p),  # Function pointer
    ("decode_put_packet", ctypes.c_void_p),  # Function pointer
    ("decode_get_frame", ctypes.c_void_p),  # Function pointer
    ("poll", ctypes.c_void_p),  # Function pointer
    ("dequeue", ctypes.c_void_p),  # Function pointer
    ("enqueue", ctypes.c_void_p),  # Function pointer
    ("reset", ctypes.c_void_p),  # Function pointer
  ]


# ============================================================================
# MPP Wrapper Class
# ============================================================================


class MPP:
  """Hardware Acceleration Wrapper for Rockchip MPP."""

  def __init__(self):
    self.available = _libmpp is not None
    if self.available:
      # Define function signatures

      # mpp_create(MppCtx **ctx, MppApi **mpi)
      _libmpp.mpp_create.argtypes = [ctypes.POINTER(MppCtx), ctypes.POINTER(ctypes.POINTER(MppApi))]
      _libmpp.mpp_create.restype = ctypes.c_int

      # mpp_init(MppCtx ctx, MppCtxType type, MppCodingType coding)
      _libmpp.mpp_init.argtypes = [MppCtx, ctypes.c_int, ctypes.c_int]
      _libmpp.mpp_init.restype = ctypes.c_int

      # mpp_destroy(MppCtx ctx)
      _libmpp.mpp_destroy.argtypes = [MppCtx]
      _libmpp.mpp_destroy.restype = ctypes.c_int

      # mpp_buffer_import(MppBuffer *buffer, MppBufferInfo *info)
      _libmpp.mpp_buffer_import.argtypes = [ctypes.POINTER(MppBuffer), ctypes.POINTER(MppBufferInfo)]
      _libmpp.mpp_buffer_import.restype = ctypes.c_int

      # mpp_buffer_put(MppBuffer buffer)
      _libmpp.mpp_buffer_put.argtypes = [MppBuffer]
      _libmpp.mpp_buffer_put.restype = ctypes.c_int

  def create_context(self, ctx_type: MppCtxType, coding: MppCodingType):
    """Create and initialize MPP context."""
    if not self.available:
      return None, None

    ctx = MppCtx()
    mpi = ctypes.POINTER(MppApi)()

    ret = _libmpp.mpp_create(ctypes.byref(ctx), ctypes.byref(mpi))
    if ret != 0:
      return None, None

    ret = _libmpp.mpp_init(ctx, ctx_type, coding)
    if ret != 0:
      _libmpp.mpp_destroy(ctx)
      return None, None

    return ctx, mpi

  def import_buffer(self, fd: int, size: int) -> Optional[MppBuffer]:
    """
    Import a DMA-BUF file descriptor into an MPP buffer.

    Args:
        fd: DMA-BUF file descriptor
        size: Size of the buffer in bytes

    Returns:
        MppBuffer handle or None if failed.
    """
    if not self.available:
      return None

    info = MppBufferInfo()
    info.type = MppBufferType.MPP_BUFFER_TYPE_EXT_DMA
    info.fd = fd
    info.size = size
    info.ptr = None
    info.hnd = None
    info.index = 0
    info.offset = 0

    mpp_buf = MppBuffer()
    ret = _libmpp.mpp_buffer_import(ctypes.byref(mpp_buf), ctypes.byref(info))

    if ret != 0:
      return None

    return mpp_buf

  def free_buffer(self, mpp_buf: MppBuffer):
    """Release an MPP buffer."""
    if self.available and mpp_buf:
      _libmpp.mpp_buffer_put(mpp_buf)


# Singleton instance
_mpp_instance = MPP()
