#!/usr/bin/env python3
"""
V4L2 Camera Direct Access
Based on lubancat v4l2cam.cpp proven patterns for RK3588
Uses direct ioctl calls for zero-copy mmap access
"""

import os
import fcntl
import mmap
import ctypes
import numpy as np
from typing import Optional, List
from dataclasses import dataclass

# V4L2 constants from linux/videodev2.h
VIDIOC_QUERYCAP = 0x80685600
VIDIOC_ENUM_FMT = 0xc0405602
VIDIOC_S_FMT = 0xc0d05605
VIDIOC_G_FMT = 0xc0d05604
VIDIOC_REQBUFS = 0xc0145608
VIDIOC_QUERYBUF = 0xc0445609
VIDIOC_QBUF = 0xc044560f
VIDIOC_DQBUF = 0xc0445611
VIDIOC_STREAMON = 0x40045612
VIDIOC_STREAMOFF = 0x40045613

V4L2_BUF_TYPE_VIDEO_CAPTURE = 1
V4L2_MEMORY_MMAP = 1
V4L2_FIELD_INTERLACED = 4

# Format codes
V4L2_PIX_FMT_YUYV = 0x56595559  # 'YUYV'
V4L2_PIX_FMT_MJPEG = 0x47504A4D  # 'MJPG'


class v4l2_capability(ctypes.Structure):
    """V4L2 capability structure"""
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
    """Pixel format structure"""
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


class v4l2_format(ctypes.Structure):
    """Format structure"""
    class _u(ctypes.Union):
        _fields_ = [
            ("pix", v4l2_pix_format),
            ("raw_data", ctypes.c_uint8 * 200),
        ]

    _fields_ = [
        ("type", ctypes.c_uint32),
        ("fmt", _u),
    ]


class v4l2_requestbuffers(ctypes.Structure):
    """Request buffers structure"""
    _fields_ = [
        ("count", ctypes.c_uint32),
        ("type", ctypes.c_uint32),
        ("memory", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32 * 2),
    ]


class v4l2_buffer(ctypes.Structure):
    """Buffer structure"""
    class _u(ctypes.Union):
        _fields_ = [
            ("offset", ctypes.c_uint32),
            ("userptr", ctypes.c_ulong),
            ("fd", ctypes.c_int32),
        ]

    class _timeval(ctypes.Structure):
        _fields_ = [
            ("tv_sec", ctypes.c_long),
            ("tv_usec", ctypes.c_long),
        ]

    _fields_ = [
        ("index", ctypes.c_uint32),
        ("type", ctypes.c_uint32),
        ("bytesused", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("field", ctypes.c_uint32),
        ("timestamp", _timeval),
        ("timecode", ctypes.c_uint32 * 4),
        ("sequence", ctypes.c_uint32),
        ("memory", ctypes.c_uint32),
        ("m", _u),
        ("length", ctypes.c_uint32),
        ("reserved2", ctypes.c_uint32),
        ("reserved", ctypes.c_uint32),
    ]


@dataclass
class CameraBuffer:
    """Memory-mapped camera buffer"""
    mmap_obj: mmap.mmap
    length: int
    offset: int


class V4L2Camera:
    """
    Direct V4L2 camera access using mmap
    Based on lubancat v4l2cam.cpp:139-195 proven pattern
    """

    def __init__(self, device: str, width: int = 1280, height: int = 720, fps: int = 15):
        self.device = device
        self.width = width
        self.height = height
        self.fps = fps
        self.fd: Optional[int] = None
        self.buffers: List[CameraBuffer] = []
        self.current_buffer = 0

    def open(self) -> bool:
        """
        Open V4L2 device with direct ioctl access
        Pattern from lubancat v4l2cam.cpp:31-40
        """
        try:
            # Open device
            self.fd = os.open(self.device, os.O_RDWR | os.O_NONBLOCK)
            if self.fd < 0:
                print(f"❌ Failed to open {self.device}")
                return False

            # Query capabilities (lubancat v4l2cam.cpp:42-50)
            if not self._query_capabilities():
                return False

            # Set format (lubancat v4l2cam.cpp:83-114)
            if not self._set_format():
                return False

            # Request buffers and mmap (lubancat v4l2cam.cpp:139-171)
            if not self._setup_buffers():
                return False

            # Start streaming
            if not self._start_streaming():
                return False

            print(f"✅ Opened {self.device}: {self.width}x{self.height} @ {self.fps}fps")
            return True

        except Exception as e:
            print(f"❌ Failed to open camera: {e}")
            if self.fd is not None:
                os.close(self.fd)
                self.fd = None
            return False

    def _query_capabilities(self) -> bool:
        """Query device capabilities (lubancat v4l2cam.cpp:42-50)"""
        cap = v4l2_capability()
        try:
            fcntl.ioctl(self.fd, VIDIOC_QUERYCAP, cap)
            print(f"📷 Camera: {cap.card.decode().strip()}")
            print(f"   Driver: {cap.driver.decode().strip()}")
            return True
        except Exception as e:
            print(f"❌ Query capabilities failed: {e}")
            return False

    def _set_format(self) -> bool:
        """
        Set video format
        Pattern from lubancat v4l2cam.cpp:83-114
        """
        fmt = v4l2_format()
        fmt.type = V4L2_BUF_TYPE_VIDEO_CAPTURE
        fmt.fmt.pix.width = self.width
        fmt.fmt.pix.height = self.height
        fmt.fmt.pix.pixelformat = V4L2_PIX_FMT_YUYV
        fmt.fmt.pix.field = V4L2_FIELD_INTERLACED

        try:
            # Set format
            fcntl.ioctl(self.fd, VIDIOC_S_FMT, fmt)

            # Get actual format (verify)
            fcntl.ioctl(self.fd, VIDIOC_G_FMT, fmt)

            self.width = fmt.fmt.pix.width
            self.height = fmt.fmt.pix.height
            self.bytesperline = fmt.fmt.pix.bytesperline
            self.sizeimage = fmt.fmt.pix.sizeimage

            print(f"   Format: YUYV {self.width}x{self.height}")
            print(f"   Size: {self.sizeimage} bytes")
            return True

        except Exception as e:
            print(f"❌ Set format failed: {e}")
            return False

    def _setup_buffers(self) -> bool:
        """
        Request buffers and mmap
        Pattern from lubancat v4l2cam.cpp:139-171
        """
        # Request buffers
        req = v4l2_requestbuffers()
        req.count = 4  # Number of buffers
        req.type = V4L2_BUF_TYPE_VIDEO_CAPTURE
        req.memory = V4L2_MEMORY_MMAP

        try:
            fcntl.ioctl(self.fd, VIDIOC_REQBUFS, req)
            print(f"   Buffers: {req.count}")

            if req.count < 2:
                print("❌ Insufficient buffers")
                return False

            # Map each buffer
            for i in range(req.count):
                buf = v4l2_buffer()
                buf.type = V4L2_BUF_TYPE_VIDEO_CAPTURE
                buf.memory = V4L2_MEMORY_MMAP
                buf.index = i

                # Query buffer
                fcntl.ioctl(self.fd, VIDIOC_QUERYBUF, buf)

                # Create mmap
                mm = mmap.mmap(
                    self.fd,
                    buf.length,
                    mmap.MAP_SHARED,
                    mmap.PROT_READ | mmap.PROT_WRITE,
                    offset=buf.m.offset
                )

                self.buffers.append(CameraBuffer(
                    mmap_obj=mm,
                    length=buf.length,
                    offset=buf.m.offset
                ))

                # Queue buffer
                fcntl.ioctl(self.fd, VIDIOC_QBUF, buf)

            return True

        except Exception as e:
            print(f"❌ Buffer setup failed: {e}")
            return False

    def _start_streaming(self) -> bool:
        """Start video streaming"""
        try:
            buf_type = ctypes.c_int(V4L2_BUF_TYPE_VIDEO_CAPTURE)
            fcntl.ioctl(self.fd, VIDIOC_STREAMON, buf_type)
            return True
        except Exception as e:
            print(f"❌ Start streaming failed: {e}")
            return False

    def read_frame(self) -> Optional[bytes]:
        """
        Read frame from mmap buffer (zero-copy)
        Pattern from lubancat v4l2cam.cpp:183-195
        """
        if self.fd is None:
            return None

        try:
            # Dequeue buffer
            buf = v4l2_buffer()
            buf.type = V4L2_BUF_TYPE_VIDEO_CAPTURE
            buf.memory = V4L2_MEMORY_MMAP
            fcntl.ioctl(self.fd, VIDIOC_DQBUF, buf)

            # Read from mmap (zero-copy)
            buffer = self.buffers[buf.index]
            buffer.mmap_obj.seek(0)
            frame_data = buffer.mmap_obj.read(buf.bytesused)

            # Requeue buffer
            fcntl.ioctl(self.fd, VIDIOC_QBUF, buf)

            return frame_data

        except Exception as e:
            # Non-blocking, EAGAIN is normal
            if e.args[0] != 11:  # EAGAIN
                print(f"⚠️ Read frame error: {e}")
            return None

    def close(self):
        """Clean up resources"""
        if self.fd is not None:
            try:
                # Stop streaming
                buf_type = ctypes.c_int(V4L2_BUF_TYPE_VIDEO_CAPTURE)
                fcntl.ioctl(self.fd, VIDIOC_STREAMOFF, buf_type)
            except:
                pass

            # Unmap buffers
            for buffer in self.buffers:
                try:
                    buffer.mmap_obj.close()
                except:
                    pass

            # Close device
            os.close(self.fd)
            self.fd = None
            self.buffers = []

            print(f"🔚 Closed {self.device}")


def yuyv_to_bgr(yuyv_data: bytes, width: int, height: int) -> np.ndarray:
    """
    Convert YUYV to BGR
    Efficient numpy implementation
    """
    # YUYV is packed: Y0 U0 Y1 V0 Y2 U1 Y3 V1 ...
    # Each pixel pair (2 pixels) = 4 bytes
    yuyv = np.frombuffer(yuyv_data, dtype=np.uint8).reshape((height, width * 2))

    # Extract Y, U, V channels
    y = yuyv[:, 0::2]  # Y values (every other byte)
    u = yuyv[:, 1::4].repeat(2, axis=1)  # U values (subsample 4:2:2)
    v = yuyv[:, 3::4].repeat(2, axis=1)  # V values (subsample 4:2:2)

    # YUV to RGB conversion (ITU-R BT.601)
    y = y.astype(np.float32)
    u = u.astype(np.float32) - 128
    v = v.astype(np.float32) - 128

    r = y + 1.402 * v
    g = y - 0.344 * u - 0.714 * v
    b = y + 1.772 * u

    # Clip and convert to uint8
    rgb = np.stack([b, g, r], axis=2).clip(0, 255).astype(np.uint8)

    return rgb