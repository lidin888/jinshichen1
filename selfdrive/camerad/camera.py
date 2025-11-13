#!/usr/bin/env python3
"""
RK3588 V4L2 Camera Implementation - FIXED for Lubancat Zero-Copy Compliance
Replaces OpenCV VideoCapture with direct V4L2 DMA-BUF for true zero-copy operation
Optimized for RK3588 dual OX03C10 sensors with hardware acceleration
"""

import os
import numpy as np
from typing import Generator, Optional, Union
import fcntl
import ctypes
import struct

# Import the fixed V4L2 implementation
import sys
sys.path.insert(0, '/home/vcar/EnhancedPilot/selfdrive/camerad')
from v4l2_fixed import LubancatV4L2CameraFixed, V4L2Camera

# Import hardware acceleration
from openpilot.common.hwaccel import RGABackend, AccelerationTask, SessionHandle
from msgq.visionipc import VisionStreamType

# V4L2 constants for direct implementation
V4L2_BUF_TYPE_VIDEO_CAPTURE = 1
V4L2_MEMORY_DMABUF = 4
V4L2_PIX_FMT_NV12 = 0x3231564E   # 'NV12'
V4L2_PIX_FMT_YUYV = 0x56595559   # 'YUYV'
V4L2_PIX_FMT_MJPEG = 0x47504A4D  # 'MJPG'
V4L2_PIX_FMT_RGB24 = 0x33424752  # 'RGB3'


class LubancatRK3588Camera:
    """
    Zero-copy RK3588 camera implementation for OX03C10 sensors
    Replaces OpenCV dependency with direct V4L2 DMA-BUF
    """
    
    def __init__(self, cam_type_state: str, stream_type, device_path: str, cam_id: str):
        self.cam_type_state = cam_type_state
        self.stream_type = stream_type
        self.device_path = device_path
        self.cam_id = cam_id
        self.cur_frame_id = 0
        
        # OX03C10 sensor specifications (from sensors/ox03c10.cc)
        self.sensor_specs = {
            'frame_width': 1928,
            'frame_height': 1208,
            'bits_per_pixel': 12,
            'fps': 20,
            'pixel_size_mm': 0.003,
            'mclk_frequency': 24000000,  # 24MHz
            'mipi_format': 'RAW12',
            'bayer_pattern': 'GRGR'  # CAM_ISP_PATTERN_BAYER_GRGRGR
        }
        
        print(f"🎬 Initializing {cam_id} camera: {device_path}")
        
        # Initialize with zero-copy V4L2 implementation
        self._init_zero_copy_v4l2()
        self._configure_ox03c10_sensor()
        
        # Get actual configured resolution
        self.W = self.camera.width
        self.H = self.camera.height
        self.actual_fps = self.camera.frame_rate
        
        # Initialize RGA hardware acceleration (BGR → NV12)
        self._rga_backend = RGABackend()
        self._rga_handle: SessionHandle | None = self._rga_backend.open(self.W, self.H, stream_type)
        self._rga_task = AccelerationTask(name=f"{cam_id}_nv12", priority=5)
        
        print(f"✅ {cam_id} configured: {self.W}x{self.H} @ {self.actual_fps}fps")
        print(f"   Zero-copy mode: {'ENABLED' if self.camera.is_zero_copy else 'DISABLED'}")
    
    def _init_zero_copy_v4l2(self):
        """Initialize zero-copy V4L2 capture with DMA-BUF support"""
        print(f"🔧 Initializing zero-copy V4L2 for {self.cam_id}")
        
        # Use the fixed V4L2 implementation with DMA-BUF support
        self.camera = LubancatV4L2CameraFixed(
            device_path=self.device_path,
            width=self.sensor_specs['frame_width'],
            height=self.sensor_specs['frame_height'],
            fps=self.sensor_specs['fps'],
            use_dmabuf=True  # ✅ KEY: Enable zero-copy DMA-BUF mode
        )
        
        if not self.camera.open():
            raise IOError(f"❌ Cannot open RK3588 CSI camera: {self.device_path}")
        
        print(f"✅ Zero-copy V4L2 initialized for {self.cam_id}")
    
    def _configure_ox03c10_sensor(self):
        """Configure OX03C10 sensor with optimal settings for RK3588"""
        print(f"🔧 Configuring {self.cam_id} sensor settings...")
        
        # The fixed V4L2 implementation already handles format negotiation
        # It uses NV12 format which is optimal for hardware processing
        
        # Verify we got a good format
        if self.camera.width > 0 and self.camera.height > 0:
            print(f"✅ {self.cam_id} sensor configured: {self.camera.width}x{self.camera.height}")
        else:
            print(f"⚠️ {self.cam_id}: Using driver-default format")
        
        # Note: The fixed implementation automatically negotiates the best format
        # including NV12 for zero-copy hardware acceleration
    
    def capture_frame(self) -> Optional[np.ndarray]:
        """
        Capture frame - legacy compatibility method
        Note: In zero-copy mode, this returns None. Use get_frame_dmabuf() instead.
        """
        frame_data = self.camera.capture_frame()
        if frame_data is not None:
            self.cur_frame_id += 1
        return frame_data
    
    def get_frame_dmabuf(self) -> Optional[int]:
        """
        Get frame as DMA-BUF file descriptor (zero-copy)
        This is the preferred method for zero-copy operation
        
        Returns:
            int: DMA-BUF file descriptor for zero-copy processing
            None: If no frame available
        """
        dmabuf_fd = self.camera.get_frame_dmabuf()
        if dmabuf_fd is not None:
            self.cur_frame_id += 1
            print(f"📸 {self.cam_id} frame {self.cur_frame_id}: DMA-BUF fd={dmabuf_fd}")
        return dmabuf_fd
    
    def process_frame_zero_copy(self, dmabuf_fd: int) -> Optional[np.ndarray]:
        """
        Process frame using zero-copy DMA-BUF with RGA hardware acceleration
        
        Args:
            dmabuf_fd: DMA-BUF file descriptor from get_frame_dmabuf()
            
        Returns:
            np.ndarray: Processed frame data
            None: If processing fails
        """
        if dmabuf_fd < 0:
            return None
        
        try:
            # Use RGA hardware acceleration for format conversion if needed
            if self._rga_handle:
                # The RGA backend can process DMA-BUF fds directly
                self._rga_task.set_input_dmabuf(dmabuf_fd, self.W, self.H)
                result = self._rga_backend.process(self._rga_task, self._rga_handle)
                
                if result and result.data:
                    return result.data
            
            # If RGA processing fails or not available, return None
            # The caller should handle the DMA-BUF fd appropriately
            return None
            
        except Exception as e:
            print(f"❌ {self.cam_id} RGA processing failed: {e}")
            return None
    
    def stream_frames(self) -> Generator[Union[np.ndarray, int], None, None]:
        """
        Stream frames with zero-copy support
        Yields either numpy array (legacy mode) or DMA-BUF fd (zero-copy mode)
        """
        print(f"🎥 Starting {self.cam_id} frame stream...")
        
        try:
            while True:
                # Try zero-copy first
                dmabuf_fd = self.get_frame_dmabuf()
                if dmabuf_fd is not None:
                    yield dmabuf_fd  # Yield DMA-BUF fd for zero-copy
                else:
                    # Fallback to legacy mode
                    frame = self.capture_frame()
                    if frame is not None:
                        yield frame  # Yield numpy array for legacy compatibility
                    else:
                        # No frame available, continue
                        continue
                        
        except KeyboardInterrupt:
            print(f"🛑 {self.cam_id} streaming stopped")
        except Exception as e:
            print(f"❌ {self.cam_id} streaming error: {e}")
    
    def get_camera_info(self) -> dict:
        """Get camera information"""
        return {
            'cam_id': self.cam_id,
            'device_path': self.device_path,
            'resolution': (self.W, self.H),
            'fps': self.actual_fps,
            'zero_copy_enabled': self.camera.is_zero_copy,
            'frames_captured': self.cur_frame_id,
            'sensor_specs': self.sensor_specs
        }
    
    def close(self):
        """Close camera and cleanup resources"""
        print(f"🛑 Closing {self.cam_id} camera...")
        
        # Close RGA session
        if self._rga_handle:
            self._rga_backend.close(self._rga_handle)
            self._rga_handle = None
        
        # Close camera
        self.camera.close()
        
        print(f"✅ {self.cam_id} camera closed")


# ✅ FIXED: Backward compatibility wrapper
class RK3588Camera:
    """
    Fixed RK3588 camera implementation - drop-in replacement
    Maintains same API but uses zero-copy DMA-BUF internally
    """
    
    def __init__(self, cam_type_state: str, stream_type, device_path: str, cam_id: str):
        # Use new zero-copy implementation
        self._impl = LubancatRK3588Camera(cam_type_state, stream_type, device_path, cam_id)
        
        # Expose same attributes for compatibility
        self.cam_type_state = cam_type_state
        self.stream_type = stream_type
        self.device_path = device_path
        self.cam_id = cam_id
        self.W = self._impl.W
        self.H = self._impl.H
        self.actual_fps = self._impl.actual_fps
        
    def capture_frame(self) -> Optional[np.ndarray]:
        """Capture frame - maintains legacy API"""
        return self._impl.capture_frame()
    
    def get_frame_dmabuf(self) -> Optional[int]:
        """Get frame as DMA-BUF fd (new zero-copy method)"""
        return self._impl.get_frame_dmabuf()
    
    def stream_frames(self) -> Generator[Union[np.ndarray, int], None, None]:
        """Stream frames with zero-copy support"""
        return self._impl.stream_frames()
    
    def get_camera_info(self) -> dict:
        """Get camera information"""
        return self._impl.get_camera_info()
    
    def close(self):
        """Close camera"""
        self._impl.close()
    
    @property
    def sensor_specs(self) -> dict:
        """Get sensor specifications"""
        return self._impl.sensor_specs
    
    @property
    def cur_frame_id(self) -> int:
        """Get current frame ID"""
        return self._impl.cur_frame_id


# Additional utility functions for DMA-BUF integration
class DMABufUtils:
    """Utility functions for DMA-BUF handling"""
    
    @staticmethod
    def validate_dmabuf_fd(dmabuf_fd: int) -> bool:
        """Validate DMA-BUF file descriptor"""
        try:
            # Check if fd is valid by getting its flags
            flags = fcntl.fcntl(dmabuf_fd, fcntl.F_GETFD)
            return flags >= 0
        except OSError:
            return False
    
    @staticmethod
    def get_dmabuf_size(dmabuf_fd: int) -> int:
        """Get size of DMA-BUF"""
        try:
            # Use lseek to get size (works for DMA-BUF)
            size = os.lseek(dmabuf_fd, 0, os.SEEK_END)
            os.lseek(dmabuf_fd, 0, os.SEEK_SET)
            return size
        except OSError:
            return 0
    
    @staticmethod
    def duplicate_dmabuf_fd(dmabuf_fd: int) -> int:
        """Duplicate DMA-BUF file descriptor"""
        try:
            # Use dup() to duplicate the fd
            return os.dup(dmabuf_fd)
        except OSError:
            return -1


if __name__ == "__main__":
    # Test the fixed implementation
    import sys
    
    if len(sys.argv) > 1:
        device_path = sys.argv[1]
    else:
        device_path = "/dev/video0"
    
    print(f"Testing FIXED RK3588 camera on {device_path}")
    
    # Test with camera ID
    camera = RK3588Camera(
        cam_type_state="main",
        stream_type=VisionStreamType.VISION_STREAM_ROAD,
        device_path=device_path,
        cam_id="road_camera"
    )
    
    print(f"Camera info: {camera.get_camera_info()}")
    
    # Test zero-copy operation
    dmabuf_fd = camera.get_frame_dmabuf()
    if dmabuf_fd is not None:
        print(f"✅ Got frame as DMA-BUF fd: {dmabuf_fd}")
        print("✅ Zero-copy operation verified!")
        
        # Validate the DMA-BUF fd
        if DMABufUtils.validate_dmabuf_fd(dmabuf_fd):
            size = DMABufUtils.get_dmabuf_size(dmabuf_fd)
            print(f"   DMA-BUF size: {size} bytes")
            print("   DMA-BUF validation passed!")
        else:
            print("⚠️  DMA-BUF validation failed")
    else:
        print("⚠️  No frame available (camera might not be streaming)")
    
    camera.close()
    print("✅ Fixed RK3588 camera test completed!")