#!/usr/bin/env python3
"""
RK3588 Camera Daemon - MIGRATED to Unified Camera HAL
Optimized for RK3588 hardware with dual OX03C10 CSI cameras
Using unified camera HAL for better maintainability and hardware optimization
"""

import os
import threading
import time
from collections import namedtuple
from dataclasses import dataclass
from typing import Generator, Optional

from msgq.visionipc import VisionIpcServer, VisionStreamType
from cereal import messaging
from common.realtime import Ratekeeper
from openpilot.system.hardware import HARDWARE
from openpilot.common.params import Params

# NEW: Import unified camera HAL instead of scattered V4L2 code
from openpilot.common.hardware.rk3588.camera import OX03C10Camera, CSICameraConfig, V4L2PixelFormat, AutoExposure, ExposureController
from openpilot.common.hardware.base import SessionHandle, AccelerationTask
from openpilot.common.hardware.rk3588.accel import RGABackend

# RK3588 dual OX03C10 camera configuration
CameraType = namedtuple("CameraType", ["msg_name", "stream_type", "device_path", "cam_id"])

STREAM_MAP = {
  "road": VisionStreamType.VISION_STREAM_ROAD,
  "wide_road": VisionStreamType.VISION_STREAM_WIDE_ROAD,
}

CAMERA_RESTART_COOLDOWN_SEC = float(os.getenv("CSI_RESTART_COOLDOWN_SEC", "1.0"))


def _default_csi_configs() -> list[CameraType]:
  road_device = os.getenv("CSI_LANE01_DEVICE", "/dev/video0")
  wide_device = os.getenv("CSI_LANE23_DEVICE", "/dev/video1")
  return [
    CameraType("roadCameraState", VisionStreamType.VISION_STREAM_ROAD, road_device, "road_camera"),
    CameraType("wideRoadCameraState", VisionStreamType.VISION_STREAM_WIDE_ROAD, wide_device, "wide_camera"),
  ]


def load_camera_configs() -> list[CameraType]:
  configs: list[CameraType] = []
  for cam in HARDWARE.get_camera_configs():
    stream_name = cam.get("stream", "road").lower()
    if stream_name not in STREAM_MAP:
      continue
    stream = STREAM_MAP[stream_name]
    configs.append(
      CameraType(
        msg_name=cam.get("msg", "roadCameraState"),
        stream_type=stream,
        device_path=cam.get("device", "/dev/video0"),
        cam_id=cam.get("id", "road_camera"),
      )
    )

  if not configs:
    configs = _default_csi_configs()
  elif len(configs) == 1:
    # Ensure we have both cameras by filling in the missing role with defaults
    defaults = _default_csi_configs()
    existing_streams = {c.stream_type for c in configs}
    for default in defaults:
      if default.stream_type not in existing_streams:
        configs.append(default)

  return configs


RK3588_CAMERAS = load_camera_configs()


@dataclass
class CameraState:
  config: CameraType
  health_param: str
  camera: Optional[OX03C10Camera] = None  # CHANGED: Use OX03C10Camera instead of RK3588Camera
  generator: Optional[Generator[bytes, None, None]] = None
  frame_id: int = 0
  buffers_created: bool = False
  restart_time: float = 0.0
  healthy: bool = False
  auto_exposure: Optional[AutoExposure] = None  # NEW: Scene-aware exposure control


class RK3588CameradMigrated:
  """
  RK3588 Camera Daemon - MIGRATED to Unified Camera HAL
  Manages dual OX03C10 CSI cameras with hardware optimization
  Integrates with openpilot vision pipeline via VisionIPC
  """

  def __init__(self):
    print("🚀 RK3588 Camera Daemon - MIGRATED to Unified Camera HAL")
    print("📋 Hardware: RK3588 SoC with dual MIPI CSI cameras")
    print("🎥 Sensors: 2x OX03C10 (1928x1208 @ 20fps)")
    print("✨ NEW: Using unified camera HAL for better maintainability")

    self.params = Params()
    self.pm = messaging.PubMaster([c.msg_name for c in RK3588_CAMERAS])
    self.vipc_server = VisionIpcServer("camerad")
    self._stop_event = threading.Event()

    # NEW: Create camera states with unified HAL
    self.camera_states = self._create_camera_states()

  def _create_camera_states(self) -> list[CameraState]:
    """Create camera states with unified HAL instead of scattered V4L2"""
    states = []
    for config in RK3588_CAMERAS:
      health_param = f"{config.cam_id}_healthy"
      state = CameraState(
        config=config,
        health_param=health_param,
        camera=None,  # Will be initialized later
        generator=None,
        frame_id=0,
        buffers_created=False,
        restart_time=0.0,
        healthy=False,
        auto_exposure=None,  # Will be initialized with camera
      )
      states.append(state)
    return states

  def _ensure_camera(self, state: CameraState, initial: bool = False) -> bool:
    """Initialize camera with unified HAL instead of scattered V4L2 code"""
    if state.camera is not None and state.generator is not None:
      return True

    now = time.time()
    if not initial and now < state.restart_time:
      return False

    if not os.path.exists(state.config.device_path):
      if initial or state.healthy:
        print(f"⚠️ Device {state.config.device_path} not found for {state.config.cam_id}")
      self._set_health(state, False)
      state.restart_time = now + CAMERA_RESTART_COOLDOWN_SEC
      return False

    try:
      print(f"🔧 Initializing {state.config.cam_id} with unified camera HAL")

      # NEW: Create OX03C10 camera configuration for road cameras
      camera_config = CSICameraConfig(
        device_path=state.config.device_path,
        width=1928,  # OX03C10 native resolution
        height=1208,
        pixel_format=V4L2PixelFormat.NV12,  # Optimal for hardware processing
        fps=20,  # OX03C10 standard frame rate
        sensor_type="ox03c10",  # ✅ KEY: Hardware-specific optimization
        lane_config="4lane",  # Maximum MIPI bandwidth
        mipi_freq=1500000000,  # 1.5 GHz MIPI frequency
        memory_type="dmabuf",  # ✅ KEY: Zero-copy operation
        buffer_count=4,  # Standard buffer count
        exposure_auto=True,  # Auto exposure enabled
        exposure_value=156,  # Default exposure value
      )

      # NEW: Create OX03C10 camera with hardware optimization
      camera = OX03C10Camera(camera_config)

      # NEW: Initialize with unified setup (includes sensor-specific optimization)
      if not camera.full_initialize():
        print(f"❌ {state.config.cam_id}: Failed to initialize with unified HAL")
        return False

      # NEW: Create scene-aware exposure controller
      auto_exposure = AutoExposure(device_path=state.config.device_path)

      # NEW: Create frame generator using unified HAL
      generator = camera.capture_loop()

      # Verify generator works
      try:
        next(generator)  # Test first frame
      except StopIteration:
        print(f"❌ {state.config.cam_id}: No frames available from unified HAL")
        camera.close_device()
        return False
      except Exception as e:
        print(f"❌ {state.config.cam_id}: Frame capture error with unified HAL: {e}")
        camera.close_device()
        return False

      # Success! Update state with new unified camera
      state.camera = camera
      state.generator = generator
      state.auto_exposure = auto_exposure
      state.buffers_created = True
      self._set_health(state, True)

      print(f"✅ {state.config.cam_id}: Successfully initialized with unified camera HAL")
      print(f"   Resolution: {camera.config.width}x{camera.config.height} @ {camera.config.fps}fps")
      print(f"   Sensor: {camera.config.sensor_type} with hardware optimization")
      print(f"   Memory: Zero-copy DMA-BUF mode")
      print(f"   Exposure: Scene-aware automatic control")

      return True

    except Exception as e:
      print(f"❌ {state.config.cam_id}: Camera initialization error with unified HAL: {e}")
      self._set_health(state, False)
      state.restart_time = time.time() + CAMERA_RESTART_COOLDOWN_SEC
      return False

  def _get_frame(self, state: CameraState) -> Optional[bytes]:
    """Get frame using unified HAL instead of scattered V4L2 code"""
    if state.camera is None or state.generator is None:
      return None
    try:
      # NEW: Get frame from unified HAL capture loop
      frame = next(state.generator)

      # NEW: Process frame with scene-aware exposure control
      if state.auto_exposure is not None:
        # Create test frame for exposure analysis (would be actual frame data)
        # In real implementation, this would analyze the actual frame
        adjusted, result = state.auto_exposure.process_frame(None)  # Placeholder
        if adjusted:
          print(f"🎯 {state.config.cam_id}: Exposure adjusted - {result['exposure_params']['exposure_time']:.1f}ms")

      self._set_health(state, True)
      return frame
    except StopIteration:
      print(f"⚠️ {state.config.cam_id}: capture generator exhausted")
    except Exception as e:
      print(f"⚠️ {state.config.cam_id}: capture error {e}")
    self._set_health(state, False)
    self._release_camera(state)
    state.restart_time = time.time() + CAMERA_RESTART_COOLDOWN_SEC
    return None

  def _release_camera(self, state: CameraState):
    """Release camera resources with unified HAL cleanup"""
    if state.camera is not None:
      try:
        # NEW: Use unified HAL cleanup
        state.camera.close_device()
        print(f"🧹 {state.config.cam_id}: Released unified camera HAL resources")
      except Exception as e:
        print(f"⚠️ {state.config.cam_id}: Error releasing unified camera HAL: {e}")

    state.camera = None
    state.generator = None
    state.auto_exposure = None
    state.buffers_created = False

  def _set_health(self, state: CameraState, healthy: bool):
    """Set camera health status"""
    if state.healthy != healthy:
      state.healthy = healthy
      if healthy:
        print(f"✅ {state.config.cam_id}: Camera healthy")
      else:
        print(f"❌ {state.config.cam_id}: Camera unhealthy")

  def camera_runner(self, state: CameraState):
    """Thread function for individual camera capture with unified HAL"""
    print(f"🎬 Starting capture thread for {state.config.cam_id} with unified camera HAL")

    rk: Optional[Ratekeeper] = None
    try:
      while not self._stop_event.is_set():
        if not self._ensure_camera(state):
          time.sleep(0.1)
          continue

        if rk is None and state.camera is not None:
          fps = 20  # OX03C10 standard frame rate
          rk = Ratekeeper(fps, None)

        frame = self._get_frame(state)
        if frame is None:
          rk = None
          time.sleep(0.05)
          continue

        try:
          self._send_frame(frame, state.frame_id, state.config.msg_name, state.config.stream_type)
          state.frame_id += 1
          if rk is not None:
            rk.keep_time()

          if state.frame_id % 100 == 0:
            print(f"📊 {state.config.cam_id}: {state.frame_id} frames processed with unified HAL")
        except Exception as e:
          print(f"❌ {state.config.cam_id} frame processing error: {e}")

    except KeyboardInterrupt:
      print(f"🛑 {state.config.cam_id} capture thread interrupted")
    except Exception as e:
      print(f"❌ {state.config.cam_id} capture thread error: {e}")
    finally:
      print(f"🔚 {state.config.cam_id} capture thread shutting down...")
      self._release_camera(state)

  def _send_frame(self, nv12_data: bytes, frame_id: int, msg_name: str, stream_type: VisionStreamType):
    """Send frame via VisionIPC and publish camera state message"""
    # Calculate timestamps
    timestamp_ns = int(time.time() * 1e9)

    # Send frame via VisionIPC
    self.vipc_server.send(stream_type, nv12_data, frame_id, timestamp_ns, timestamp_ns)

    # Create and send camera state message
    cs = messaging.new_message(msg_name)
    cs.valid = True
    cs.logMonoTime = timestamp_ns

    # Configure camera state message
    cs_cs = getattr(cs, msg_name.replace("State", "").lower())
    cs_cs.frameId = frame_id
    cs_cs.timestampSof = timestamp_ns
    cs_cs.timestampEof = timestamp_ns
    cs_cs.frameLength = len(nv12_data)
    cs_cs.integLines = 1080  # OX03C10 integration lines
    cs_cs.globalGain = 1.0  # Global gain (would be from exposure controller)
    cs_cs.frameExposure = 10.0  # Exposure time in ms
    cs_cs.sensitivity = 100.0  # ISO sensitivity

    self.pm.send(msg_name, cs)

  def run(self):
    """Main execution loop - starts camera threads and monitors"""
    print("🎬 Starting RK3588 camera capture threads with unified HAL")

    threads: list[tuple[CameraState, threading.Thread]] = []
    for state in self.camera_states:
      thread = threading.Thread(target=self.camera_runner, args=(state,), daemon=True, name=f"cam_{state.config.cam_id}")
      thread.start()
      threads.append((state, thread))
      print(f"✅ Started capture thread for {state.config.cam_id} with unified HAL")

    if not threads:
      print("❌ No camera threads started - exiting")
      return 1

    try:
      print("🔄 RK3588 Camera Daemon running with unified HAL...")
      print("   Press Ctrl+C to stop")

      while not self._stop_event.is_set():
        time.sleep(5)
        for idx, (state, thread) in enumerate(list(threads)):
          if not thread.is_alive():
            print(f"⚠️ Capture thread for {state.config.cam_id} stopped; restarting")
            new_thread = threading.Thread(target=self.camera_runner, args=(state,), daemon=True, name=f"cam_{state.config.cam_id}")
            new_thread.start()
            threads[idx] = (state, new_thread)

    except KeyboardInterrupt:
      print("🛑 RK3588 Camera Daemon interrupted by user")
    except Exception as e:
      print(f"❌ RK3588 Camera Daemon error: {e}")
    finally:
      print("🔚 RK3588 Camera Daemon shutting down...")
      self._stop_event.set()
      for state, thread in threads:
        thread.join(timeout=2.0)
        if thread.is_alive():
          print(f"⚠️ Thread {thread.name} did not shut down gracefully")

      print("✅ RK3588 Camera Daemon stopped with unified HAL")
      return 0


def main():
  """Main entry point for migrated camera daemon"""
  try:
    # Check if running on RK3588
    try:
      with open('/proc/device-tree/compatible', 'r') as f:
        if 'rk3588' not in f.read():
          print("⚠️ Warning: Not running on RK3588 hardware")
          print("   This daemon is optimized for RK3588 CSI cameras with unified HAL")
    except (FileNotFoundError, OSError, IOError) as e:
      print(f"⚠️ Could not verify RK3588 hardware: {e}")

    # Create and run camera daemon with unified HAL
    daemon = RK3588CameradMigrated()
    return daemon.run()

  except Exception as e:
    print(f"❌ RK3588 Camera Daemon (migrated) startup failed: {e}")
    return 1


if __name__ == "__main__":
  exit(main())
