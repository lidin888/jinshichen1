#!/usr/bin/env python3
"""
RGA Hardware Resize for RK3588
Based on lubancat rga_func.h and main_video.cc proven patterns
Provides zero-CPU image scaling using RK3588 RGA hardware
"""

import ctypes
import numpy as np
from typing import Optional

# RGA format constants (from im2d_type.h)
RK_FORMAT_RGB_888 = 0x0
RK_FORMAT_BGR_888 = 0x1
RK_FORMAT_YCbCr_422_SP = 0x10  # NV16
RK_FORMAT_YCbCr_420_SP = 0x11  # NV12


class rga_buffer_t(ctypes.Structure):
    """
    RGA buffer descriptor
    From lubancat im2d_type.h
    """
    _fields_ = [
        ("vir_addr", ctypes.c_void_p),
        ("phy_addr", ctypes.c_void_p),
        ("fd", ctypes.c_int),
        ("width", ctypes.c_int),
        ("height", ctypes.c_int),
        ("wstride", ctypes.c_int),
        ("hstride", ctypes.c_int),
        ("format", ctypes.c_int),
    ]


class im_rect(ctypes.Structure):
    """Rectangle for crop/ROI operations"""
    _fields_ = [
        ("x", ctypes.c_int),
        ("y", ctypes.c_int),
        ("width", ctypes.c_int),
        ("height", ctypes.c_int),
    ]


class RGAResize:
    """
    Hardware-accelerated image resize using RK3588 RGA
    Pattern from lubancat main_video.cc:270-280
    """

    def __init__(self):
        self.librga = None
        self.available = False

        try:
            # Try to load RGA library
            self.librga = ctypes.CDLL('/usr/lib/aarch64-linux-gnu/librga.so')

            # Define function signatures
            self._setup_functions()

            self.available = True
            print("✅ RGA hardware acceleration available")

        except Exception as e:
            print(f"⚠️ RGA not available, will use software fallback: {e}")
            self.available = False

    def _setup_functions(self):
        """Setup RGA function signatures"""
        # imresize function (from lubancat im2d_single.h:61)
        self.imresize = self.librga.imresize
        self.imresize.argtypes = [rga_buffer_t, rga_buffer_t]
        self.imresize.restype = ctypes.c_int

        # imcheck function (validation)
        self.imcheck = self.librga.imcheck
        self.imcheck.argtypes = [
            rga_buffer_t, rga_buffer_t,
            im_rect, im_rect
        ]
        self.imcheck.restype = ctypes.c_int

    def resize(self, src: np.ndarray, dst_width: int, dst_height: int) -> np.ndarray:
        """
        Hardware resize using RGA
        Pattern from lubancat main_video.cc:273-280

        Args:
            src: Source image (BGR or RGB)
            dst_width: Target width
            dst_height: Target height

        Returns:
            Resized image
        """
        if not self.available:
            # Fallback to software resize
            import cv2
            return cv2.resize(src, (dst_width, dst_height))

        try:
            src_height, src_width = src.shape[:2]

            # Allocate destination buffer
            dst = np.zeros((dst_height, dst_width, 3), dtype=np.uint8)

            # Wrap source buffer
            src_buf = rga_buffer_t()
            src_buf.vir_addr = src.ctypes.data
            src_buf.width = src_width
            src_buf.height = src_height
            src_buf.wstride = src_width
            src_buf.hstride = src_height
            src_buf.format = RK_FORMAT_BGR_888  # OpenCV uses BGR

            # Wrap destination buffer
            dst_buf = rga_buffer_t()
            dst_buf.vir_addr = dst.ctypes.data
            dst_buf.width = dst_width
            dst_buf.height = dst_height
            dst_buf.wstride = dst_width
            dst_buf.hstride = dst_height
            dst_buf.format = RK_FORMAT_BGR_888

            # Validate operation (lubancat pattern)
            src_rect = im_rect(0, 0, src_width, src_height)
            dst_rect = im_rect(0, 0, dst_width, dst_height)

            ret = self.imcheck(src_buf, dst_buf, src_rect, dst_rect)
            if ret != 0:
                print(f"⚠️ RGA check failed: {ret}, using software fallback")
                import cv2
                return cv2.resize(src, (dst_width, dst_height))

            # Hardware resize
            ret = self.imresize(src_buf, dst_buf)
            if ret != 0:
                print(f"⚠️ RGA resize failed: {ret}, using software fallback")
                import cv2
                return cv2.resize(src, (dst_width, dst_height))

            return dst

        except Exception as e:
            print(f"⚠️ RGA resize error: {e}, using software fallback")
            import cv2
            return cv2.resize(src, (dst_width, dst_height))

    def resize_bgr_to_nv12(self, src_bgr: np.ndarray, dst_width: int, dst_height: int) -> bytes:
        """
        Resize BGR and convert to NV12 in one operation
        Uses RGA format conversion capability

        Args:
            src_bgr: Source BGR image
            dst_width: Target width
            dst_height: Target height

        Returns:
            NV12 encoded bytes
        """
        # First resize with RGA
        resized_bgr = self.resize(src_bgr, dst_width, dst_height)

        # Convert to NV12 (can be RGA-accelerated in future)
        # For now use proven pattern from camera_rk3588.py
        return self._bgr_to_nv12_manual(resized_bgr)

    @staticmethod
    def _bgr_to_nv12_manual(bgr_frame: np.ndarray) -> bytes:
        """
        Manual BGR to NV12 conversion
        Reuses proven pattern from camera_rk3588.py:153-188
        """
        import cv2

        try:
            # Convert BGR to YUV420 (I420)
            yuv_frame = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2YUV_I420)

            height, width = bgr_frame.shape[:2]

            # Extract Y, U, V planes from I420
            y_plane = yuv_frame[:height, :]
            u_plane = yuv_frame[height:height + height//4, :width//2]
            v_plane = yuv_frame[height + height//4:height + height//2, :width//2]

            # Reshape U and V planes for NV12 interleaving
            u_reshaped = u_plane.reshape(-1)
            v_reshaped = v_plane.reshape(-1)

            # Interleave U and V for NV12 format
            uv_interleaved = np.empty((u_reshaped.size + v_reshaped.size,), dtype=np.uint8)
            uv_interleaved[0::2] = u_reshaped
            uv_interleaved[1::2] = v_reshaped

            # Combine Y plane with interleaved UV plane for NV12
            nv12_data = np.concatenate([y_plane.flatten(), uv_interleaved])

            return nv12_data.tobytes()

        except Exception as e:
            print(f"❌ NV12 conversion error: {e}")
            # Fallback: grayscale
            gray = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2GRAY)
            height, width = gray.shape
            y_plane = gray.flatten()
            uv_plane = np.zeros(height * width // 2, dtype=np.uint8)
            return np.concatenate([y_plane, uv_plane]).tobytes()


# Global RGA instance (singleton pattern)
_rga_instance: Optional[RGAResize] = None


def get_rga() -> RGAResize:
    """Get global RGA instance (singleton)"""
    global _rga_instance
    if _rga_instance is None:
        _rga_instance = RGAResize()
    return _rga_instance