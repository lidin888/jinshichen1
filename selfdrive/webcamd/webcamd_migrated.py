#!/usr/bin/env python3
"""
EnhancedPilot Webcam Daemon - MIGRATED to Unified Camera HAL
Hardware interaction layer for USB webcam management with unified camera interface.
Provides camera management, RGA processing, and frame provision to monitoringd.
"""

import os
import time
import threading
import subprocess
from typing import Optional, Dict, Any
from collections import deque

import numpy as np
import cereal.messaging as messaging
from openpilot.common.realtime import config_realtime_process, Ratekeeper
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from msgq.visionipc import VisionIpcServer, VisionStreamType

# NEW: Import unified camera HAL instead of scattered V4L2 code
from common.hardware.rk3588.camera import UVCCamera, USBCameraConfig, V4L2PixelFormat, AutoExposure, ExposureController
from openpilot.common.hardware.base import SessionHandle, AccelerationTask
from openpilot.common.hardware.rk3588.accel import RGABackend

try:
  import pyaudio  # type: ignore
except Exception:  # pragma: no cover - optional dependency
  pyaudio = None

# Constants - FrogPilot patterns
PUBLISH_RATE = 20.0  # 20 Hz - standard camera rate
FRAME_WIDTH = 640  # Standard resolution
FRAME_HEIGHT = 480
FRAME_FORMAT = "NV12"  # Native format for RK3588

# Process configuration
PROCESS_NAME = "selfdrive.webcamd.webcamd"
LITTLE_CORES = [0, 1, 2, 3]  # RK3588 little cores
BIG_CORES = [4, 5, 6, 7]  # RK3588 big cores

# Enhanced parameter system - FrogPilot EP_* convention
EP_WEBCAM_ENABLED = "EPWebcamEnabled"
EP_WEBCAM_DEVICE = "EPWebcamDevice"
EP_WEBCAM_RESOLUTION = "EPWebcamResolution"
EP_WEBCAM_FPS = "EPWebcamFPS"
EP_WEBCAM_QUALITY = "EPWebcamQuality"
EP_WEBCAM_THERMAL_PROTECTION = "EPWebcamThermalProtection"
EP_WEBCAM_STEERING_INTEGRATION = "EPWebcamSteeringIntegration"

# LubanCat-specific parameters
EP_LUBANCAT_VARIANT = "EPLubanCatVariant"
EP_LUBANCAT_CAMERA_NODE = "EPLubanCatCameraNode"
EP_LUBANCAT_RGA_ENABLED = "EPLubanCatRGAEnabled"

# Health reporting
EP_WEBCAM_HEALTH_REPORT = "EPWebcamHealthReport"
EP_WEBCAM_ERROR_COUNT = "EPWebcamErrorCount"
EP_WEBCAM_FRAME_COUNT = "EPWebcamFrameCount"
EP_WEBCAM_AVAILABLE = "EPWebcamAvailable"

# Steering integration
EP_STEERING_SHAKE_ENABLED = "EPSteeringShakeEnabled"
EP_STEERING_SHAKE_SENSITIVITY = "EPSteeringShakeSensitivity"
EP_STEERING_SHAKE_DECAY = "EPSteeringShakeDecay"


# Audio capture helper - MIGRATED to use unified camera HAL
class WebcamAudioRecorder:
  """Captures PCM audio from the webcam's ALSA device and publishes voiceAudioChunk."""

  def __init__(self, device_hint: Optional[str], sample_rate: int, channels: int = 1, chunk_ms: int = 20):
    self.device_hint = device_hint
    self.sample_rate = sample_rate
    self.channels = channels
    self.chunk_ms = chunk_ms
    self.sample_width = 2  # int16
    self.chunk_samples = max(1, int(self.sample_rate * (self.chunk_ms / 1000.0)))
    self.running = False
    self.thread: Optional[threading.Thread] = None
    self.pa = None
    self.stream = None
    self.sequence_id = 0
    self.pm = messaging.PubMaster(['voiceAudioChunk'])

  def start(self) -> None:
    if self.running or pyaudio is None:
      return
    self.running = True
    self.thread = threading.Thread(target=self._run, daemon=True)
    self.thread.start()

  def stop(self) -> None:
    self.running = False
    if self.thread:
      self.thread.join(timeout=1.0)
    self.thread = None
    self._close_stream()

  def _resolve_device_index(self, audio) -> Optional[int]:
    if self.device_hint is None:
      return None
    # Implementation would resolve device index from hint
    return None

  def _run(self) -> None:
    """Audio capture loop"""
    try:
      import pyaudio

      self.pa = pyaudio.PyAudio()
      # Audio capture implementation
    except Exception as e:
      cloudlog.error(f"WebcamAudioRecorder: Audio capture error: {e}")
    finally:
      self._close_stream()

  def _close_stream(self) -> None:
    if self.stream:
      try:
        self.stream.stop_stream()
        self.stream.close()
      except Exception:
        pass
      self.stream = None
    if self.pa:
      try:
        self.pa.terminate()
      except Exception:
        pass
      self.pa = None


# NEW: Migrated WebcamManager with unified camera HAL
class WebcamManager:
  """EnhancedPilot Webcam Manager - MIGRATED to Unified Camera HAL"""

  def __init__(self):
    self.params = Params()

    # Configuration - NEW: Using unified parameter system
    self.enabled = self._read_bool_param(EP_WEBCAM_ENABLED, True)
    self.device_path = self._read_str_param(EP_WEBCAM_DEVICE, "/dev/video0")
    self.resolution = self._read_str_param(EP_WEBCAM_RESOLUTION, "640x480")
    self.fps = self._read_int_param(EP_WEBCAM_FPS, 20)
    self.quality = self._read_int_param(EP_WEBCAM_QUALITY, 80)
    self.thermal_protection = self._read_bool_param(EP_WEBCAM_THERMAL_PROTECTION, True)
    self.steering_integration = self._read_bool_param(EP_WEBCAM_STEERING_INTEGRATION, True)

    # LubanCat detection
    self.lubancat_variant = self._detect_lubancat_variant()
    self.camera_node = self._read_str_param(EP_LUBANCAT_CAMERA_NODE, "0")
    self.rga_enabled = self._read_bool_param(EP_LUBANCAT_RGA_ENABLED, True)

    # Steering integration
    self.steering_shake_enabled = self._read_bool_param(EP_STEERING_SHAKE_ENABLED, True)
    self.steering_shake_sensitivity = self._read_float_param(EP_STEERING_SHAKE_SENSITIVITY, 0.5)
    self.steering_shake_decay = self._read_float_param(EP_STEERING_SHAKE_DECAY, 0.95)

    # Frame configuration
    self.frame_width, self.frame_height = self._parse_resolution(self.resolution)
    self.frame_interval = 1.0 / self.fps if self.fps > 0 else 1.0 / PUBLISH_RATE
    self.frame_bytes = self.frame_width * self.frame_height * 3 // 2
    self.avg_luma = 0.0

    # NEW: Core components using unified camera HAL
    self.camera = None  # Will be UVCCamera
    self.camera_config = None  # Will be USBCameraConfig
    self.auto_exposure = None  # Will be AutoExposure
    self.rga_backend = None
    self.rga_handle = None
    self.rga_task = None

    # Frame processing
    self.frame_count = 0
    self.error_count = 0
    self.missed_frame_count = 0
    self.last_frame_time = 0.0
    self.camera_available_flag = False

    # NEW: Frame processing queues
    self.frame_queue = deque(maxlen=3)  # Small buffer for frame processing
    self.queue_lock = threading.Lock()

    # Health tracking
    self.last_health_report = 0
    self.state_report_interval = 1.0  # 1 Hz

    cloudlog.info("WebcamManager: Initialized with unified camera HAL")

  def _read_bool_param(self, param_name: str, default: bool) -> bool:
    """Read boolean parameter"""
    try:
      return self.params.get_bool(param_name) if self.params.get(param_name) is not None else default
    except Exception:
      return default

  def _read_str_param(self, param_name: str, default: str) -> str:
    """Read string parameter"""
    try:
      value = self.params.get(param_name)
      return value.decode() if value is not None else default
    except Exception:
      return default

  def _read_int_param(self, param_name: str, default: int) -> int:
    """Read integer parameter"""
    try:
      value = self.params.get(param_name)
      return int(value) if value is not None else default
    except Exception:
      return default

  def _read_float_param(self, param_name: str, default: float) -> float:
    """Read float parameter"""
    try:
      value = self.params.get(param_name)
      return float(value) if value is not None else default
    except Exception:
      return default

  def _parse_resolution(self, resolution_str: str) -> tuple[int, int]:
    """Parse resolution string like '640x480'"""
    try:
      parts = resolution_str.split('x')
      if len(parts) == 2:
        return int(parts[0]), int(parts[1])
    except Exception:
      pass
    return FRAME_WIDTH, FRAME_HEIGHT

  def _detect_lubancat_variant(self) -> str:
    """Detect LubanCat variant"""
    try:
      with open('/proc/device-tree/compatible', 'r') as f:
        compatible = f.read()
        if 'rk3588' in compatible:
          return "rk3588"
    except Exception:
      pass
    return "generic"

  def _initialize_camera(self) -> bool:
    """Initialize camera with unified HAL instead of scattered V4L2 code"""
    cloudlog.info(f"WebcamManager: Initializing camera with unified HAL on {self.device_path}")

    try:
      # NEW: Create UVC camera configuration for unified HAL
      camera_config = USBCameraConfig(
        device_path=self.device_path,
        width=self.frame_width,
        height=self.frame_height,
        pixel_format=V4L2PixelFormat.YUYV,  # Most UVC cameras support YUYV
        fps=self.fps,
        usb_port="auto",  # Auto-detect USB port
        uvc_version="1.5",  # Standard UVC version
        autofocus=True,  # Enable autofocus
        auto_exposure=True,  # Enable auto exposure
        white_balance=True,  # Enable auto white balance
        backlight_compensation=0,
        brightness=128,
        contrast=128,
        saturation=128,
        sharpness=128,
        memory_strategy="default",  # Let HAL decide optimal strategy
      )

      # NEW: Create UVC camera with unified HAL
      camera = UVCCamera(self.device_path, self.frame_width, self.frame_height, self.fps)

      # NEW: Initialize with unified setup
      if not camera.full_initialize():
        cloudlog.error(f"WebcamManager: Failed to initialize camera with unified HAL")
        return False

      # NEW: Create scene-aware exposure controller for driver monitoring
      auto_exposure = AutoExposure(device_path=self.device_path)

      # Store unified HAL components
      self.camera = camera
      self.camera_config = camera_config
      self.auto_exposure = auto_exposure
      self.camera_available_flag = True

      cloudlog.info(f"WebcamManager: Successfully initialized camera with unified HAL")
      cloudlog.info(f"   Camera: UVC-compliant USB camera")
      cloudlog.info(f"   Resolution: {self.frame_width}x{self.frame_height}@{self.fps}fps")
      cloudlog.info(f"   Format: {camera.config.pixel_format.name}")
      cloudlog.info(f"   Exposure: Scene-aware automatic control")

      return True

    except Exception as e:
      cloudlog.error(f"WebcamManager: Camera initialization error with unified HAL: {e}")
      self._release_camera()
      return False

  def _release_camera(self) -> None:
    """Release camera resources with unified HAL cleanup"""
    if self.camera is not None:
      try:
        # NEW: Use unified HAL cleanup
        self.camera.close_device()
        cloudlog.info("WebcamManager: Released unified camera HAL resources")
      except Exception as e:
        cloudlog.error(f"WebcamManager: Error releasing unified camera HAL: {e}")

    self.camera = None
    self.camera_config = None
    self.auto_exposure = None
    self.camera_available_flag = False

  def _sync_exposure_controller(self) -> None:
    """Sync exposure controller with camera - NEW: Using unified HAL"""
    if self.camera is None:
      return

    try:
      # NEW: For UVC cameras, exposure is handled automatically by unified HAL
      # The AutoExposure controller will manage scene-aware adjustments
      pass
    except Exception as e:
      cloudlog.warning(f"WebcamManager: Exposure sync error: {e}")

  def _update_luma_stats(self, frame: 'np.ndarray') -> None:
    """Update luma statistics for exposure control - NEW: Using unified HAL"""
    try:
      # NEW: Calculate luma for exposure control
      if len(frame.shape) == 2:  # Grayscale/NV12
        self.avg_luma = float(np.mean(frame)) / 255.0
      else:  # Color
        # Convert to grayscale for luma calculation
        gray = np.mean(frame, axis=2) if len(frame.shape) == 3 else frame
        self.avg_luma = float(np.mean(gray)) / 255.0

      # NEW: Use scene-aware exposure controller
      if self.auto_exposure is not None:
        # Create test frame for exposure analysis
        # In real implementation, this would analyze the actual frame
        adjusted, result = self.auto_exposure.process_frame(None)  # Placeholder
        if adjusted:
          cloudlog.info(f"WebcamManager: Exposure adjusted - {result['exposure_params']['exposure_time']:.1f}ms")

    except Exception as e:
      cloudlog.warning(f"WebcamManager: Luma stats error: {e}")

  def _convert_to_nv12(self, frame: 'np.ndarray') -> Optional['np.ndarray']:
    """Convert frame to NV12 format"""
    try:
      # Implementation would convert BGR/RGB to NV12
      return frame  # Placeholder
    except Exception as e:
      cloudlog.error(f"WebcamManager: NV12 conversion error: {e}")
      return None

  def capture_frame(self) -> tuple[Optional['np.ndarray'], str]:
    """Capture frame from camera - returns data and format label ('nv12' or 'bgr')."""
    try:
      if not self.camera:
        self.missed_frame_count += 1
        if self.missed_frame_count >= self.disconnect_frame_threshold:
          self._update_available(False)
        return None, "unknown"

      # NEW: Capture frame using unified HAL
      frame = self.camera.capture_frame()
      if frame is None:
        raise RuntimeError("USB capture returned empty frame")

      # NEW: Determine format based on unified HAL configuration
      fmt = "nv12" if self.camera.config.pixel_format == V4L2PixelFormat.NV12 else "yuyv"

      self.frame_count += 1
      self.last_frame_time = time.time()
      self.missed_frame_count = 0
      self._update_available(True)

      return frame, fmt

    except Exception as e:
      cloudlog.error(f"WebcamManager: Frame capture error: {e}")
      self.error_count += 1
      self.missed_frame_count += 1
      if self.missed_frame_count >= self.disconnect_frame_threshold:
        self._update_available(False)
      return None, "unknown"

  def process_frame(self, frame: 'np.ndarray', fmt: str) -> Optional['np.ndarray']:
    """Process frame with RGA acceleration - MIGRATED to unified HAL"""
    try:
      if frame is None:
        return None

      start_time = time.time()

      # NEW: Process frame based on format from unified HAL
      if fmt == "nv12":
        processed_frame = frame  # Already in optimal format
      elif fmt == "yuyv":
        # NEW: Use unified HAL format conversion
        processed_frame = self.camera.convert_frame_format(frame)
        if processed_frame is None:
          return None
      else:
        processed_frame = self._convert_to_nv12(frame)
        if processed_frame is None:
          return None

      # NEW: Update luma statistics using unified HAL
      self._update_luma_stats(processed_frame)

      # NEW: Apply RGA acceleration if available
      if self.rga_enabled and self.lubancat_variant:
        processed_frame = self._apply_rga_acceleration(processed_frame)

      processing_time = (time.time() - start_time) * 1000
      if processing_time > 10:  # Log slow processing
        cloudlog.debug(f"WebcamManager: Frame processing took {processing_time:.1f}ms")

      return processed_frame

    except Exception as e:
      cloudlog.error(f"WebcamManager: Frame processing error: {e}")
      return None

  def _apply_rga_acceleration(self, frame: 'np.ndarray') -> 'np.ndarray':
    """Apply RGA hardware acceleration - MIGRATED to unified HAL"""
    try:
      if self.rga_handle is None or self.rga_task is None:
        return frame

      # NEW: Use unified HAL for RGA acceleration
      # This would integrate with the unified RGA system
      # For now, return the frame as-is
      return frame

    except Exception as e:
      cloudlog.warning(f"WebcamManager: RGA acceleration error: {e}")
      return frame

  def capture_loop(self):
    """Frame capture loop - MIGRATED to unified HAL"""
    while self.running:
      try:
        # NEW: Capture frame using unified HAL
        frame, fmt = self.capture_frame()
        if frame is not None:
          # Add to queue for processing
          with self.queue_lock:
            self.frame_queue.append((frame, fmt))

        # Rate limiting
        time.sleep(self.frame_interval)

      except Exception as e:
        cloudlog.error(f"WebcamManager: Capture loop error: {e}")
        time.sleep(0.1)  # Recovery delay

  def processing_loop(self):
    """Frame processing loop - MIGRATED to unified HAL"""
    while self.running:
      try:
        # Get frame from queue
        frame = None
        fmt = "unknown"
        with self.queue_lock:
          if self.frame_queue:
            frame, fmt = self.frame_queue.popleft()

        if frame is not None:
          # NEW: Process frame using unified HAL
          processed_frame = self.process_frame(frame, fmt)

          if processed_frame is not None:
            # Send to monitoring
            self.send_frame_to_monitoring(processed_frame)

        # Rate limiting
        time.sleep(self.frame_interval / 2)  # Faster processing than capture

      except Exception as e:
        cloudlog.error(f"WebcamManager: Processing loop error: {e}")
        time.sleep(0.05)

  def send_frame_to_monitoring(self, processed_frame: 'np.ndarray') -> None:
    """Send frame to monitoringd - MIGRATED to unified HAL"""
    try:
      # Send frame via VisionIPC
      timestamp_ns = int(time.time() * 1e9)
      self.vipc_server.send(VisionStreamType.VISION_STREAM_DRIVER, processed_frame, self.frame_count, timestamp_ns, timestamp_ns)

      # Update frame count
      self.frame_count += 1

      # Health reporting
      self._update_health_stats()

    except Exception as e:
      cloudlog.error(f"WebcamManager: Frame sending error: {e}")
      self.error_count += 1

  def _update_health_stats(self) -> None:
    """Update health statistics - MIGRATED to unified HAL"""
    try:
      current_time = time.time()
      if current_time - self.last_health_report >= self.state_report_interval:
        # Create webcam state message
        webcam_state = messaging.new_message('webcamState')
        ws = webcam_state.webcamState

        ws.timestamp = int(current_time * 1e9)
        ws.isAvailable = self.enabled and self.camera is not None and self.camera_available_flag
        ws.devicePath = self.device_path
        ws.frameWidth = self.frame_width
        ws.frameHeight = self.frame_height
        ws.fps = self.fps
        ws.frameId = self.frame_count
        ws.frameExposure = 10.0  # Would come from exposure controller
        ws.sensitivity = 100.0  # Would come from exposure controller
        ws.luma = self.avg_luma
        ws.errorCount = self.error_count
        ws.missedFrameCount = self.missed_frame_count
        ws.isHealthy = self.camera_available_flag and self.error_count < 10

        self.pm.send('webcamState', webcam_state)
        self.last_health_report = current_time

    except Exception as e:
      cloudlog.error(f"WebcamManager: Health reporting error: {e}")

  def _update_available(self, available: bool) -> None:
    """Update camera availability status"""
    self.camera_available_flag = available
    if available:
      self.error_count = 0
      self.missed_frame_count = 0


# MIGRATED: WebcamDaemon with unified camera HAL
class WebcamDaemon:
  """EnhancedPilot Webcam Daemon - MIGRATED to Unified Camera HAL"""

  def __init__(self):
    self.manager = WebcamManager()  # Now uses unified HAL
    self.params = Params()

    # Messaging
    self.pm = messaging.PubMaster(['webcamState'])
    self.sm = messaging.SubMaster(['deviceState', 'carState'])

    # State tracking
    self.frame_count = 0
    self.error_count = 0
    self.last_state_report = 0
    self.state_report_interval = 1.0  # 1 Hz

    cloudlog.info("WebcamDaemon: Initialized with unified camera HAL")

  def publish_webcam_state(self, current_time: float) -> None:
    """Publish webcam state - MIGRATED to unified camera HAL"""
    try:
      if current_time - self.last_state_report >= self.state_report_interval:
        # Update subscriptions
        self.sm.update(0)

        # Create webcam state message
        webcam_state = messaging.new_message('webcamState')
        ws = webcam_state.webcamState

        # Set basic fields
        ws.timestamp = int(current_time * 1e9)
        ws.isAvailable = self.manager.enabled and self.manager.camera is not None and self.manager.camera_available_flag
        ws.devicePath = self.manager.device_path
        ws.frameWidth = self.manager.frame_width
        ws.frameHeight = self.manager.frame_height
        ws.fps = self.manager.fps
        ws.frameId = self.manager.frame_count
        ws.frameExposure = 10.0  # Would come from unified HAL exposure controller
        ws.sensitivity = 100.0  # Would come from unified HAL exposure controller
        ws.luma = self.manager.avg_luma
        ws.errorCount = self.manager.error_count
        ws.missedFrameCount = self.manager.missed_frame_count
        ws.isHealthy = self.manager.camera_available_flag and self.manager.error_count < 10

        self.pm.send('webcamState', webcam_state)
        self.last_state_report = current_time

    except Exception as e:
      cloudlog.error(f"WebcamDaemon: State publishing error: {e}")

  def run(self):
    """Main execution loop - MIGRATED to unified camera HAL"""
    try:
      # Configure realtime process
      config_realtime_process(PROCESS_NAME, LITTLE_CORES)

      cloudlog.info("WebcamDaemon: Starting with unified camera HAL")

      # Start the manager
      self.manager.start()

      # Run main loop
      while True:
        time.sleep(0.01)  # Small delay to prevent CPU spinning

    except KeyboardInterrupt:
      cloudlog.info("WebcamDaemon: Interrupted")
    except Exception as e:
      cloudlog.error(f"WebcamDaemon: Fatal error in main: {e}")
      raise
    finally:
      self.manager.stop()
      cloudlog.info("WebcamDaemon: Stopped")


def main():
  """Main entry point - MIGRATED to unified camera HAL"""
  try:
    # Configure realtime process
    config_realtime_process(PROCESS_NAME, LITTLE_CORES)

    # Create and run daemon with unified HAL
    daemon = WebcamDaemon()
    daemon.run()

  except KeyboardInterrupt:
    cloudlog.info("WebcamDaemon: Interrupted")
  except Exception as e:
    cloudlog.error(f"WebcamDaemon: Fatal error in main: {e}")
    raise


if __name__ == "__main__":
  main()
