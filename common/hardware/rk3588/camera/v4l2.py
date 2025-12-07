"""Unified V4L2 implementation for RK3588 camera HAL.

Consolidates V4L2 code from multiple locations:
- selfdrive/camerad/v4l2.py
- common/v4l2/v4l2_core.py
- common/v4l2/usb.py

Provides unified interface for both DMA-BUF (zero-copy) and MMAP modes.
"""

import os
import fcntl
import mmap
import select
import ctypes
import struct
import numpy as np
from typing import Optional, List, Union, Generator, Tuple
from dataclasses import dataclass
from enum import Enum

# V4L2 constants from linux/videodev2.h
VIDIOC_QUERYCAP = 0x80685600
VIDIOC_ENUM_FMT = 0xC0405602
VIDIOC_S_FMT = 0xC0D05605
VIDIOC_G_FMT = 0xC0D05604
VIDIOC_S_PARM = 0xC0D05616
VIDIOC_G_PARM = 0xC0D05615
VIDIOC_REQBUFS = 0xC0145608
VIDIOC_QUERYBUF = 0xC0445609
VIDIOC_QBUF = 0xC044560F
VIDIOC_DQBUF = 0xC0445611
VIDIOC_STREAMON = 0x40045612
VIDIOC_STREAMOFF = 0x40045613
VIDIOC_EXPBUF = 0xC0405610  # Export buffer to DMA-BUF


V4L2_BUF_TYPE_VIDEO_CAPTURE = 1
V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE = 9  # ✅ ADDED: Multi-plane support
V4L2_MEMORY_MMAP = 1
V4L2_MEMORY_DMABUF = 4
V4L2_FIELD_INTERLACED = 4
V4L2_FIELD_ANY = 0

# Capabilities
V4L2_CAP_VIDEO_CAPTURE = 0x00000001
V4L2_CAP_VIDEO_CAPTURE_MPLANE = 0x00001000
V4L2_CAP_STREAMING = 0x04000000

# Pixel formats
V4L2_PIX_FMT_NV12 = 0x3231564E  # 'NV12'
V4L2_PIX_FMT_YUYV = 0x56595559  # 'YUYV'
V4L2_PIX_FMT_MJPEG = 0x47504A4D  # 'MJPG'
V4L2_PIX_FMT_RGB24 = 0x33424752  # 'RGB3'
V4L2_PIX_FMT_NV21 = 0x3132564E  # 'NV21'

# DMA heap constants for zero-copy allocation
DMA_HEAP_UNCACHE_PATH = "/dev/dma_heap/system-uncached"
DMA_HEAP_PATH = "/dev/dma_heap/system"
DMA_HEAP_IOCTL_ALLOC = 0xC0104800


class V4L2PixelFormat(Enum):
  """Supported pixel formats."""

  NV12 = V4L2_PIX_FMT_NV12
  YUYV = V4L2_PIX_FMT_YUYV
  MJPEG = V4L2_PIX_FMT_MJPEG
  RGB24 = V4L2_PIX_FMT_RGB24
  NV21 = V4L2_PIX_FMT_NV21


@dataclass
class V4L2Config:
  """V4L2 camera configuration."""

  device_path: str
  width: int = 640
  height: int = 480
  pixel_format: V4L2PixelFormat = V4L2PixelFormat.NV12
  fps: int = 30
  buffer_count: int = 4
  memory_type: str = "dmabuf"  # "dmabuf" or "mmap"
  exposure_auto: bool = True
  exposure_value: int = 156


class v4l2_capability(ctypes.Structure):
  """V4L2 capability structure."""

  _fields_ = [
    ("driver", ctypes.c_char * 16),
    ("card", ctypes.c_char * 32),
    ("bus_info", ctypes.c_char * 32),
    ("version", ctypes.c_uint32),
    ("capabilities", ctypes.c_uint32),
    ("device_caps", ctypes.c_uint32),
    ("reserved", ctypes.c_uint32 * 3),
  ]


class v4l2_pix_format(ctypes.Structure):
  """V4L2 pixel format structure (Single Plane)."""

  _fields_ = [
    ("width", ctypes.c_uint32),
    ("height", ctypes.c_uint32),
    ("pixelformat", ctypes.c_uint32),
    ("field", ctypes.c_uint32),
    ("bytesperline", ctypes.c_uint32),
    ("sizeimage", ctypes.c_uint32),
    ("colorspace", ctypes.c_uint32),
    ("priv", ctypes.c_uint32),
    ("flags", ctypes.c_uint32),
    ("ycbcr_enc", ctypes.c_uint32),
    ("quantization", ctypes.c_uint32),
    ("xfer_func", ctypes.c_uint32),
  ]


class v4l2_plane_pix_format(ctypes.Structure):
  """V4L2 plane pixel format."""

  _fields_ = [
    ("sizeimage", ctypes.c_uint32),
    ("bytesperline", ctypes.c_uint32),
    ("reserved", ctypes.c_uint16 * 7),
  ]


class v4l2_pix_format_mplane(ctypes.Structure):
  """V4L2 pixel format structure (Multi Plane)."""

  _fields_ = [
    ("width", ctypes.c_uint32),
    ("height", ctypes.c_uint32),
    ("pixelformat", ctypes.c_uint32),
    ("field", ctypes.c_uint32),
    ("colorspace", ctypes.c_uint32),
    ("plane_fmt", v4l2_plane_pix_format * 8),
    ("num_planes", ctypes.c_uint8),
    ("flags", ctypes.c_uint8),
    ("ycbcr_enc", ctypes.c_uint8),
    ("quantization", ctypes.c_uint8),
    ("xfer_func", ctypes.c_uint8),
    ("reserved", ctypes.c_uint8 * 7),
  ]


class v4l2_format(ctypes.Structure):
  """V4L2 format union."""

  class _fmt(ctypes.Union):
    _fields_ = [
      ("pix", v4l2_pix_format),
      ("pix_mp", v4l2_pix_format_mplane),
      ("raw_data", ctypes.c_uint8 * 200),
    ]

  _fields_ = [
    ("type", ctypes.c_uint32),
    ("fmt", _fmt),
  ]


class v4l2_plane(ctypes.Structure):
  """V4L2 plane structure."""

  class _m(ctypes.Union):
    _fields_ = [
      ("mem_offset", ctypes.c_uint32),
      ("userptr", ctypes.c_ulong),
      ("fd", ctypes.c_int32),
    ]

  _fields_ = [
    ("bytesused", ctypes.c_uint32),
    ("length", ctypes.c_uint32),
    ("m", _m),
    ("data_offset", ctypes.c_uint32),
    ("reserved", ctypes.c_uint32 * 11),
  ]


class v4l2_buffer(ctypes.Structure):
  """V4L2 buffer structure with MPLANE support."""

  class _m(ctypes.Union):
    _fields_ = [
      ("offset", ctypes.c_uint32),
      ("userptr", ctypes.c_ulong),
      ("planes", ctypes.POINTER(v4l2_plane)),
      ("fd", ctypes.c_int32),
    ]

  _fields_ = [
    ("index", ctypes.c_uint32),
    ("type", ctypes.c_uint32),
    ("bytesused", ctypes.c_uint32),
    ("flags", ctypes.c_uint32),
    ("field", ctypes.c_uint32),
    ("timestamp", ctypes.c_uint64),
    ("timecode", ctypes.c_uint32 * 2),
    ("sequence", ctypes.c_uint32),
    ("memory", ctypes.c_uint32),
    ("m", _m),
    ("length", ctypes.c_uint32),
    ("reserved2", ctypes.c_uint32),
    ("reserved", ctypes.c_uint32 * 4),
  ]


class v4l2_requestbuffers(ctypes.Structure):
  """V4L2 request buffers structure."""

  _fields_ = [
    ("count", ctypes.c_uint32),
    ("type", ctypes.c_uint32),
    ("memory", ctypes.c_uint32),
    ("reserved", ctypes.c_uint32 * 2),
  ]


@dataclass
class V4L2Buffer:
  """V4L2 buffer metadata."""

  index: int
  length: int
  bytesused: int
  timestamp: int
  memory_type: str  # "mmap" or "dmabuf"
  mmap_obj: Optional[mmap.mmap] = None
  dmabuf_fd: Optional[int] = None
  userptr_addr: Optional[int] = None


class DMABufManager:
  """DMA-BUF manager for zero-copy operation."""

  def __init__(self, heap_path: str = DMA_HEAP_PATH):
    self.heap_fd = -1
    self.heap_path = heap_path
    self.buffers: List[int] = []  # DMA-BUF file descriptors

  def open_heap(self) -> bool:
    """Open DMA heap device."""
    try:
      self.heap_fd = os.open(self.heap_path, os.O_RDWR)
      return self.heap_fd >= 0
    except (OSError, IOError):
      return False

  def allocate_buffer(self, size: int) -> Optional[int]:
    """Allocate DMA-BUF buffer."""
    if self.heap_fd < 0:
      return None

    # DMA heap allocation data structure
    class dma_heap_allocation_data(ctypes.Structure):
      _fields_ = [
        ("len", ctypes.c_uint64),
        ("fd", ctypes.c_uint32),
        ("fd_flags", ctypes.c_uint32),
        ("heap_flags", ctypes.c_uint64),
      ]

    alloc_data = dma_heap_allocation_data()
    alloc_data.len = size
    alloc_data.fd = 0
    alloc_data.fd_flags = os.O_RDWR | os.O_CLOEXEC
    alloc_data.heap_flags = 0

    try:
      result = fcntl.ioctl(self.heap_fd, DMA_HEAP_IOCTL_ALLOC, alloc_data)
      if result == 0:
        self.buffers.append(alloc_data.fd)
        return alloc_data.fd
    except (OSError, IOError):
      pass
    return None

  def close_heap(self):
    """Close DMA heap and cleanup buffers."""
    # Close all allocated buffers
    for fd in self.buffers:
      try:
        os.close(fd)
      except OSError:
        pass
    self.buffers.clear()

    # Close heap device
    if self.heap_fd >= 0:
      try:
        os.close(self.heap_fd)
      except OSError:
        pass
      self.heap_fd = -1


class V4L2Camera:
  """Unified V4L2 camera implementation with DMA-BUF and MMAP support."""

  def __init__(self, config: V4L2Config):
    self.config = config
    self.fd = -1
    self.buffers: List[V4L2Buffer] = []
    self.dmabuf_manager: Optional[DMABufManager] = None
    self.streaming = False
    self.frame_count = 0
    self.buf_type = V4L2_BUF_TYPE_VIDEO_CAPTURE  # Default to single plane
    self.is_mplane = False

  def open_device(self) -> bool:
    """Open V4L2 device."""
    try:
      self.fd = os.open(self.config.device_path, os.O_RDWR | os.O_NONBLOCK)
      if self.fd < 0:
        return False

      # Query capabilities to determine buffer type
      caps = self.query_capabilities()
      if caps:
        capabilities = caps['capabilities']
        if capabilities & V4L2_CAP_VIDEO_CAPTURE_MPLANE:
          self.buf_type = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE
          self.is_mplane = True
          print(f"✅ Device {self.config.device_path} supports MPLANE")
        elif capabilities & V4L2_CAP_VIDEO_CAPTURE:
          self.buf_type = V4L2_BUF_TYPE_VIDEO_CAPTURE
          self.is_mplane = False
          print(f"ℹ️ Device {self.config.device_path} uses Single Plane")
        else:
          print(f"❌ Device {self.config.device_path} does not support video capture")
          return False

      return True
    except (OSError, IOError) as e:
      print(f"Failed to open {self.config.device_path}: {e}")
      return False

  def query_capabilities(self) -> Optional[dict]:
    """Query device capabilities."""
    if self.fd < 0:
      return None

    cap = v4l2_capability()
    try:
      fcntl.ioctl(self.fd, VIDIOC_QUERYCAP, cap)
      return {
        'driver': cap.driver.decode('utf-8').strip(),
        'card': cap.card.decode('utf-8').strip(),
        'bus_info': cap.bus_info.decode('utf-8').strip(),
        'version': cap.version,
        'capabilities': cap.capabilities,
        'device_caps': cap.device_caps,
      }
    except (OSError, IOError) as e:
      print(f"Failed to query capabilities: {e}")
      return None

  def set_format(self) -> bool:
    """Set video format and parameters."""
    if self.fd < 0:
      return False

    # Set format
    fmt = v4l2_format()
    fmt.type = self.buf_type

    if self.is_mplane:
      fmt.fmt.pix_mp.width = self.config.width
      fmt.fmt.pix_mp.height = self.config.height
      fmt.fmt.pix_mp.pixelformat = self.config.pixel_format.value
      fmt.fmt.pix_mp.field = V4L2_FIELD_ANY
      fmt.fmt.pix_mp.num_planes = 1  # NV12 usually 1 plane in V4L2 (interleaved) or 2?
      # Note: NV12 in V4L2 is usually 1 plane (Y+UV interleaved) or 2 planes.
      # But standard V4L2 NV12 is often treated as 1 plane in MPLANE if contiguous?
      # Let's trust the driver to fix it up.
    else:
      fmt.fmt.pix.width = self.config.width
      fmt.fmt.pix.height = self.config.height
      fmt.fmt.pix.pixelformat = self.config.pixel_format.value
      fmt.fmt.pix.field = V4L2_FIELD_ANY

    try:
      fcntl.ioctl(self.fd, VIDIOC_S_FMT, fmt)

      # Update config with actual values
      if self.is_mplane:
        self.config.width = fmt.fmt.pix_mp.width
        self.config.height = fmt.fmt.pix_mp.height
        # self.config.pixel_format = V4L2PixelFormat(fmt.fmt.pix_mp.pixelformat)
      else:
        self.config.width = fmt.fmt.pix.width
        self.config.height = fmt.fmt.pix.height
        # self.config.pixel_format = V4L2PixelFormat(fmt.fmt.pix.pixelformat)
      return True
    except (OSError, IOError) as e:
      print(f"Failed to set format: {e}")
      return False

  def request_buffers(self) -> bool:
    """Request V4L2 buffers."""
    if self.fd < 0:
      return False

    # Initialize DMA-BUF manager if needed
    if self.config.memory_type == "dmabuf":
      self.dmabuf_manager = DMABufManager()
      if not self.dmabuf_manager.open_heap():
        print("Failed to open DMA heap, falling back to MMAP")
        self.config.memory_type = "mmap"

    # Request buffers
    req = v4l2_requestbuffers()
    req.count = self.config.buffer_count
    req.type = self.buf_type
    req.memory = V4L2_MEMORY_DMABUF if self.config.memory_type == "dmabuf" else V4L2_MEMORY_MMAP

    try:
      fcntl.ioctl(self.fd, VIDIOC_REQBUFS, req)
      if req.count < 2:
        print(f"Insufficient buffer memory: {req.count} buffers")
        return False
      self.config.buffer_count = req.count
      return True
    except (OSError, IOError) as e:
      print(f"Failed to request buffers: {e}")
      return False

  def setup_buffers(self) -> bool:
    """Setup buffers for capture."""
    if self.fd < 0:
      return False

    self.buffers = []

    for i in range(self.config.buffer_count):
      if self.config.memory_type == "dmabuf":
        if not self._setup_dmabuf_buffer(i):
          return False
      else:  # mmap
        if not self._setup_mmap_buffer(i):
          return False

    return True

  def _setup_dmabuf_buffer(self, index: int) -> bool:
    """Setup DMA-BUF buffer."""
    # Query buffer
    buf = v4l2_buffer()
    buf.type = self.buf_type
    buf.memory = V4L2_MEMORY_DMABUF
    buf.index = index

    # For MPLANE, we need to allocate planes array
    planes = (v4l2_plane * 8)()
    if self.is_mplane:
      buf.m.planes = ctypes.cast(planes, ctypes.POINTER(v4l2_plane))
      buf.length = 1  # Assuming 1 plane for now

    try:
      fcntl.ioctl(self.fd, VIDIOC_QUERYBUF, buf)
    except (OSError, IOError) as e:
      print(f"Failed to query buffer {index}: {e}")
      return False

    # Allocate DMA-BUF
    # For MPLANE, length is in planes[0].length
    length = planes[0].length if self.is_mplane else buf.length

    dmabuf_fd = self.dmabuf_manager.allocate_buffer(length)
    if dmabuf_fd is None:
      print(f"Failed to allocate DMA-BUF for buffer {index}")
      return False

    # Create buffer object
    v4l2_buf = V4L2Buffer(index=index, length=length, bytesused=0, timestamp=0, memory_type="dmabuf", dmabuf_fd=dmabuf_fd)

    self.buffers.append(v4l2_buf)
    return True

  def _setup_mmap_buffer(self, index: int) -> bool:
    """Setup MMAP buffer."""
    # Query buffer
    buf = v4l2_buffer()
    buf.type = self.buf_type
    buf.memory = V4L2_MEMORY_MMAP
    buf.index = index

    planes = (v4l2_plane * 8)()
    if self.is_mplane:
      buf.m.planes = ctypes.cast(planes, ctypes.POINTER(v4l2_plane))
      buf.length = 1

    try:
      fcntl.ioctl(self.fd, VIDIOC_QUERYBUF, buf)
    except (OSError, IOError) as e:
      print(f"Failed to query buffer {index}: {e}")
      return False

    # Map buffer
    length = planes[0].length if self.is_mplane else buf.length
    offset = planes[0].m.mem_offset if self.is_mplane else buf.m.offset

    try:
      mmap_obj = mmap.mmap(self.fd, length, mmap.PROT_READ | mmap.PROT_WRITE, mmap.MAP_SHARED, offset=offset)
    except (OSError, IOError) as e:
      print(f"Failed to mmap buffer {index}: {e}")
      return False

    # Create buffer object
    v4l2_buf = V4L2Buffer(index=index, length=length, bytesused=0, timestamp=0, memory_type="mmap", mmap_obj=mmap_obj)

    self.buffers.append(v4l2_buf)
    return True

  def queue_buffers(self) -> bool:
    """Queue all buffers for capture."""
    if self.fd < 0:
      return False

    for buf in self.buffers:
      if not self.queue_buffer(buf):
        return False
    return True

  def queue_buffer(self, buf: V4L2Buffer) -> bool:
    """Return buffer to queue."""
    if self.fd < 0:
      return False

    v4l2_buf = v4l2_buffer()
    v4l2_buf.type = self.buf_type
    v4l2_buf.memory = V4L2_MEMORY_DMABUF if buf.memory_type == "dmabuf" else V4L2_MEMORY_MMAP
    v4l2_buf.index = buf.index

    planes = (v4l2_plane * 8)()
    if self.is_mplane:
      v4l2_buf.m.planes = ctypes.cast(planes, ctypes.POINTER(v4l2_plane))
      v4l2_buf.length = 1

    if buf.memory_type == "dmabuf":
      if self.is_mplane:
        planes[0].m.fd = buf.dmabuf_fd
        planes[0].length = buf.length
      else:
        v4l2_buf.m.fd = buf.dmabuf_fd

    try:
      fcntl.ioctl(self.fd, VIDIOC_QBUF, v4l2_buf)
      return True
    except (OSError, IOError) as e:
      print(f"Failed to queue buffer {buf.index}: {e}")
      return False

  def start_streaming(self) -> bool:
    """Start video streaming."""
    if self.fd < 0:
      return False

    try:
      fcntl.ioctl(self.fd, VIDIOC_STREAMON, self.buf_type)
      self.streaming = True
      return True
    except (OSError, IOError) as e:
      print(f"Failed to start streaming: {e}")
      return False

  def capture_frame(self, timeout_ms: int = 1000) -> Optional[V4L2Buffer]:
    """Capture a single frame."""
    if not self.streaming or self.fd < 0:
      return None

    # Wait for frame ready
    if not self._wait_for_frame(timeout_ms):
      return None

    # Dequeue buffer
    buf = v4l2_buffer()
    buf.type = self.buf_type
    buf.memory = V4L2_MEMORY_DMABUF if self.config.memory_type == "dmabuf" else V4L2_MEMORY_MMAP

    planes = (v4l2_plane * 8)()
    if self.is_mplane:
      buf.m.planes = ctypes.cast(planes, ctypes.POINTER(v4l2_plane))
      buf.length = 1

    try:
      fcntl.ioctl(self.fd, VIDIOC_DQBUF, buf)
    except (OSError, IOError) as e:
      print(f"Failed to dequeue buffer: {e}")
      return None

    # Update buffer metadata
    v4l2_buf = self.buffers[buf.index]
    if self.is_mplane:
      v4l2_buf.bytesused = planes[0].bytesused
    else:
      v4l2_buf.bytesused = buf.bytesused

    v4l2_buf.timestamp = buf.timestamp
    self.frame_count += 1

    return v4l2_buf

  def _wait_for_frame(self, timeout_ms: int) -> bool:
    """Wait for frame to be ready."""
    if self.fd < 0:
      return False

    # Use select to wait for data
    ready, _, _ = select.select([self.fd], [], [], timeout_ms / 1000.0)
    return len(ready) > 0

  def stop_streaming(self) -> bool:
    """Stop video streaming."""
    if not self.streaming or self.fd < 0:
      return False

    try:
      fcntl.ioctl(self.fd, VIDIOC_STREAMOFF, self.buf_type)
      self.streaming = False
      return True
    except (OSError, IOError) as e:
      print(f"Failed to stop streaming: {e}")
      return False

  def get_frame_data(self, buf: V4L2Buffer) -> Optional[np.ndarray]:
    """Get frame data as numpy array."""
    if buf.memory_type == "mmap" and buf.mmap_obj is not None:
      # Return view of mmap buffer
      return np.frombuffer(buf.mmap_obj, dtype=np.uint8, count=buf.bytesused)
    elif buf.memory_type == "dmabuf" and buf.dmabuf_fd is not None:
      # Map DMA-BUF temporarily for access
      try:
        size = buf.length
        mmap_obj = mmap.mmap(buf.dmabuf_fd, size, mmap.PROT_READ, mmap.MAP_SHARED)
        data = np.frombuffer(mmap_obj, dtype=np.uint8, count=buf.bytesused)
        mmap_obj.close()
        return data
      except (OSError, IOError):
        return None
    return None

  def close_device(self):
    """Close V4L2 device and cleanup."""
    if self.streaming:
      self.stop_streaming()

    # Unmap buffers
    for buf in self.buffers:
      if buf.memory_type == "mmap" and buf.mmap_obj is not None:
        try:
          buf.mmap_obj.close()
        except OSError:
          pass

    self.buffers.clear()

    # Cleanup DMA-BUF manager
    if self.dmabuf_manager is not None:
      self.dmabuf_manager.close_heap()
      self.dmabuf_manager = None

    # Close device
    if self.fd >= 0:
      try:
        os.close(self.fd)
      except OSError:
        pass
      self.fd = -1

  def __enter__(self):
    """Context manager entry."""
    if self.open_device():
      return self
    return None

  def __exit__(self, exc_type, exc_val, exc_tb):
    """Context manager exit."""
    self.close_device()

  def capture_loop(self) -> Generator[V4L2Buffer, None, None]:
    """Generator for continuous frame capture."""
    if not self.start_streaming():
      return

    try:
      while True:
        buf = self.capture_frame()
        if buf is not None:
          yield buf
          # Return buffer to queue
          self.queue_buffer(buf)
        else:
          # Small delay on capture failure
          import time

          time.sleep(0.001)
    finally:
      self.stop_streaming()


def yuyv_to_nv12(yuyv_data: np.ndarray, width: int, height: int) -> np.ndarray:
  """Convert YUYV to NV12 format for hardware processing."""
  # YUYV is interleaved: Y0 U0 Y1 V0 Y2 U1 Y3 V1 ...
  # NV12 has Y plane followed by interleaved UV plane

  # Extract Y channel (luminance) - every even byte
  y_plane = yuyv_data[0::2].reshape(height, width)

  # Extract UV channels (chrominance) - every odd byte, subsampled by 2
  uv_plane = yuyv_data[1::2].reshape(height, width)
  uv_plane_subsampled = uv_plane[:, 0::2]  # Take every other column

  # Combine Y and UV planes
  nv12_size = width * height + (width * height // 2)
  nv12 = np.empty(nv12_size, dtype=np.uint8)
  nv12[: width * height] = y_plane.flatten()
  nv12[width * height :] = uv_plane_subsampled.flatten()

  return nv12
