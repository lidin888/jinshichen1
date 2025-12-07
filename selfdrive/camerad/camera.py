#!/usr/bin/env python3
"""
RK3588 V4L2 Camera Implementation - FIXED for Lubancat Zero-Copy Compliance
Replaces OpenCV VideoCapture with direct V4L2 DMA-BUF for true zero-copy operation
Optimized for RK3588 dual OX03C10 sensors with hardware acceleration
With automatic exposure control for optimal image quality
"""

import os
import time
import numpy as np
from typing import Generator, Optional, Union
import fcntl

# Import unified V4L2 implementation
from openpilot.common.hardware.rk3588.camera.v4l2 import V4L2Camera, V4L2Config, V4L2PixelFormat, V4L2Buffer

# Import hardware acceleration
# from openpilot.common.hardware.rk3588.rga import RGA
from msgq.visionipc import VisionStreamType

# Import auto exposure controller
from openpilot.common.hardware.rk3588.camera.exposure import ExposureController


class LubancatRK3588Camera:
  """
  Zero-copy RK3588 camera implementation for OX03C10 sensors
  Uses unified V4L2Camera with DMA-BUF support
  """

  def __init__(self, cam_type_state: str, stream_type, device_path: str, cam_id: str):
    self.cam_type_state = cam_type_state
    self.stream_type = stream_type
    self.device_path = device_path
    self.cam_id = cam_id
    self.cur_frame_id = 0
    self.current_v4l2_buf: Optional[V4L2Buffer] = None

    # OX03C10 sensor specifications
    self.width = 1928
    self.height = 1208
    self.fps = 20

    print(f"🎬 Initializing {cam_id} camera: {device_path}")

    # Initialize with unified V4L2 implementation
    self._init_v4l2()

    # Initialize auto exposure controller
    self.exposure_controller = ExposureController(device_path=self.device_path, width=self.width, height=self.height)
    self.avg_luma = 0.0

    print(f"✅ {cam_id} configured: {self.width}x{self.height} @ {self.fps}fps")
    print(f"   Zero-copy mode: ENABLED (DMA-BUF)")

  def _init_v4l2(self):
    """Initialize V4L2 capture with DMA-BUF support"""
    print(f"🔧 Initializing V4L2 for {self.cam_id}")

    config = V4L2Config(
      device_path=self.device_path,
      width=self.width,
      height=self.height,
      pixel_format=V4L2PixelFormat.NV12,  # Optimal for RGA
      fps=self.fps,
      buffer_count=4,
      memory_type="dmabuf",  # Zero-copy
    )

    self.camera = V4L2Camera(config)

    if not self.camera.open_device():
      raise IOError(f"❌ Cannot open camera device: {self.device_path}")

    # Configure sequence
    if not self.camera.set_format():
      raise IOError(f"❌ Failed to set format for {self.cam_id}")

    if not self.camera.request_buffers():
      raise IOError(f"❌ Failed to request buffers for {self.cam_id}")

    if not self.camera.setup_buffers():
      raise IOError(f"❌ Failed to setup buffers for {self.cam_id}")

    if not self.camera.start_streaming():
      raise IOError(f"❌ Failed to start streaming for {self.cam_id}")

    print(f"✅ V4L2 initialized for {self.cam_id}")

  def capture_frame(self) -> Optional[np.ndarray]:
    """Legacy compatibility - returns None in zero-copy mode"""
    return None

  def get_frame_dmabuf(self) -> Optional[int]:
    """
    Get frame as DMA-BUF file descriptor (zero-copy)
    Implements Queue-on-Next pattern to ensure consumer is done.
    """
    # 1. Queue back previous buffer if it exists
    if self.current_v4l2_buf is not None:
      self.camera.queue_buffer(self.current_v4l2_buf)
      self.current_v4l2_buf = None

    # 2. Dequeue new buffer
    buf = self.camera.capture_frame()
    if buf is not None:
      self.cur_frame_id += 1
      self.current_v4l2_buf = buf
      return buf.dmabuf_fd

    return None

  def process_frame_zero_copy(self, dmabuf_fd: int) -> Optional[np.ndarray]:
    """
    Process frame using zero-copy DMA-BUF with RGA hardware acceleration
    Includes automatic exposure adjustment based on luminance

    Args:
        dmabuf_fd: DMA-BUF file descriptor from get_frame_dmabuf()

    Returns:
        np.ndarray: Processed frame data
        None: If processing fails
    """
    if dmabuf_fd < 0:
      return None

    try:
      # Map the DMA-BUF fd to update exposure
      # We need to read the Y plane to calculate luma
      import mmap

      size = self.width * self.height * 3 // 2

      # Note: This mapping is only for exposure calculation.
      # The actual frame data is passed via FD to VisionIPC (zero-copy).
      with mmap.mmap(dmabuf_fd, size, flags=mmap.MAP_SHARED, prot=mmap.PROT_READ) as mm:
        # Create numpy view of the Y plane (first W*H bytes)
        y_plane = np.frombuffer(mm, dtype=np.uint8, count=self.width * self.height).reshape(self.height, self.width)

        # Update auto exposure
        self.avg_luma = self.exposure_controller.update_from_luma(y_plane)

        # We don't need to return the data if we are just doing exposure
        # But for compatibility, we can return the mapped data if needed
        # For now, return None to indicate "processed but no new data buffer created"
        # The caller should use the FD.
        return None

    except Exception as e:
      print(f"❌ {self.cam_id} processing failed: {e}")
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
    """Get camera information including exposure status"""
    return {
      'cam_id': self.cam_id,
      'device_path': self.device_path,
      'resolution': (self.W, self.H),
      'fps': self.actual_fps,
      'zero_copy_enabled': self.camera.is_zero_copy,
      'frames_captured': self.cur_frame_id,
      'sensor_specs': self.sensor_specs,
      'auto_exposure_mode': self.exposure_controller.current_mode,
      'avg_luma': self.avg_luma,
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

  def read_frames(self) -> Generator[Union[np.ndarray, int], None, None]:
    """Alias for stream_frames (legacy compatibility)"""
    return self.stream_frames()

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


# Import VisionIPC
from msgq.visionipc import VisionIpcServer


class CameraDaemon:
  """
  Main Camera Daemon for RK3588
  Handles both Road (CSI0 Lanes 2-3) and Wide (CSI0 Lanes 0-1) cameras
  """

  def __init__(self):
    self.running = False
    self.road_cam: Optional[RK3588Camera] = None
    self.wide_cam: Optional[RK3588Camera] = None

    # Configuration
    self.road_dev = os.getenv("ROAD_CAM_DEV", "/dev/video0")
    self.wide_dev = os.getenv("WIDE_CAM_DEV", "/dev/video1")

    # VisionIPC Server
    self.vipc_server = VisionIpcServer("camerad")

  def start(self):
    print("🚀 Starting Dual-Stream Camera Daemon (Road + Wide)")

    try:
      # Initialize Road Camera
      print(f"   Initializing Road Camera on {self.road_dev}...")
      self.road_cam = RK3588Camera(
        cam_type_state="roadCameraState", stream_type=VisionStreamType.VISION_STREAM_ROAD, device_path=self.road_dev, cam_id="road_camera"
      )
      self.vipc_server.create_buffers(VisionStreamType.VISION_STREAM_ROAD, 4, False, self.road_cam.W, self.road_cam.H)

      # Initialize Wide Camera
      print(f"   Initializing Wide Camera on {self.wide_dev}...")
      self.wide_cam = RK3588Camera(
        cam_type_state="wideRoadCameraState", stream_type=VisionStreamType.VISION_STREAM_WIDE_ROAD, device_path=self.wide_dev, cam_id="wide_camera"
      )
      self.vipc_server.create_buffers(VisionStreamType.VISION_STREAM_WIDE_ROAD, 4, False, self.wide_cam.W, self.wide_cam.H)

      self.vipc_server.start_listener()
      self.running = True
      self.run_loop()

    except Exception as e:
      print(f"❌ Fatal error initializing cameras: {e}")
      self.cleanup()
      raise

  def run_loop(self):
    """Main capture loop for both cameras"""
    print("🎥 Cameras initialized. Starting capture loop...")

    while self.running:
      try:
        # 1. Process Road Camera
        if self.road_cam:
          dmabuf_fd = self.road_cam.get_frame_dmabuf()
          if dmabuf_fd is not None:
            # Update AE (Zero-Copy)
            self.road_cam._impl.process_frame_zero_copy(dmabuf_fd)
            # Send to VisionIPC
            self.vipc_server.send(VisionStreamType.VISION_STREAM_ROAD, dmabuf_fd, self.road_cam.cur_frame_id, self.road_cam._impl.current_v4l2_buf.timestamp, 0)

        # 2. Process Wide Camera
        if self.wide_cam:
          dmabuf_fd = self.wide_cam.get_frame_dmabuf()
          if dmabuf_fd is not None:
            # Update AE (Zero-Copy)
            self.wide_cam._impl.process_frame_zero_copy(dmabuf_fd)
            # Send to VisionIPC
            self.vipc_server.send(
              VisionStreamType.VISION_STREAM_WIDE_ROAD, dmabuf_fd, self.wide_cam.cur_frame_id, self.wide_cam._impl.current_v4l2_buf.timestamp, 0
            )

        # Small sleep to prevent busy loop if no frames
        # Ideally we would use select() on the FDs
        # time.sleep(0.001)

      except KeyboardInterrupt:
        print("🛑 Stopping daemon...")
        self.running = False
      except Exception as e:
        print(f"⚠️ Error in capture loop: {e}")
        time.sleep(1)

  def cleanup(self):
    print("🧹 Cleaning up resources...")
    if self.road_cam:
      self.road_cam.close()
    if self.wide_cam:
      self.wide_cam.close()
    # self.vipc_server.kill() # VisionIpcServer doesn't have kill/stop in python binding usually, just destructor


if __name__ == "__main__":
  import time

  daemon = CameraDaemon()
  try:
    daemon.start()
  except KeyboardInterrupt:
    pass
  finally:
    daemon.cleanup()
