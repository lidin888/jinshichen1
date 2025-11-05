#!/usr/bin/env python3
"""
webcamd - combined driver-facing USB webcam and microphone daemon.

Captures frames from a Logitech-style USB webcam positioned in front of the driver,
publishes them on the driver VisionIPC stream, and keeps a live audio capture thread
ready for future LLMD voice-command integrations. Both video and audio availability
are tracked via Params so downstream features can auto-disable when the USB device
is disconnected.
"""
from __future__ import annotations

import glob
import os
import threading
import time
from collections import deque
from typing import List, Optional, Tuple

import cv2
import numpy as np

try:
  import pyaudio  # type: ignore
  HAS_PYAUDIO = True
except ImportError:
  pyaudio = None  # type: ignore
  HAS_PYAUDIO = False

from cereal import log
import cereal.messaging as messaging
from msgq.visionipc import VisionIpcServer, VisionStreamType
from openpilot.common.params import Params
from openpilot.common.realtime import Ratekeeper, config_realtime_process, LITTLE_CORES
from openpilot.common.rga_inference import rga_resize, get_rga_pool
from openpilot.common.swaglog import cloudlog

DEFAULT_DEVICE = os.getenv("WEBCAM_DRIVER_DEVICE", os.getenv("WEBCAM_DEVICE", "/dev/video4"))
DEFAULT_WIDTH = int(os.getenv("WEBCAM_DRIVER_WIDTH", os.getenv("WEBCAM_WIDTH", "1280")))
DEFAULT_HEIGHT = int(os.getenv("WEBCAM_DRIVER_HEIGHT", os.getenv("WEBCAM_HEIGHT", "720")))
DEFAULT_FPS = float(os.getenv("WEBCAM_DRIVER_FPS", os.getenv("WEBCAM_FPS", "20")))
DEFAULT_AUDIO_RATE = int(os.getenv("WEBCAM_AUDIO_RATE", "16000"))
DEFAULT_AUDIO_CHANNELS = int(os.getenv("WEBCAM_AUDIO_CHANNELS", "1"))
DEFAULT_AUDIO_PACKET_TIME = float(os.getenv("WEBCAM_AUDIO_PACKET_TIME", "0.020"))
DEFAULT_AUDIO_DEVICE = os.getenv("WEBCAM_AUDIO_DEVICE")
MIRROR_FRAME = os.getenv("WEBCAM_MIRROR", "1").lower() not in ("0", "false", "no")

PARAM_KEY_VIDEO = "WebcamDriverReady"
PARAM_KEY_AUDIO = "WebcamMicReady"


def _select_audio_input(preferred_name: Optional[str]) -> Optional[int]:
  if not HAS_PYAUDIO:
    return None

  audio = pyaudio.PyAudio()
  try:
    candidates: list[tuple[int, dict]] = []
    device_count = audio.get_device_count()
    for idx in range(device_count):
      info = audio.get_device_info_by_index(idx)
      if int(info.get("maxInputChannels", 0)) <= 0:
        continue
      candidates.append((idx, info))

    if not candidates:
      return None

    if preferred_name:
      preferred_lower = preferred_name.lower()
      if preferred_lower.isdigit():
        numeric_idx = int(preferred_lower)
        if any(idx == numeric_idx for idx, _ in candidates):
          return numeric_idx
      else:
        for idx, info in candidates:
          if preferred_lower in info.get("name", "").lower():
            return idx

    usb_candidates = [idx for idx, info in candidates if "usb" in info.get("name", "").lower()]
    if usb_candidates:
      return usb_candidates[0]

    try:
      default_device = audio.get_default_input_device_info()
      default_idx = int(default_device["index"])
      if any(idx == default_idx for idx, _ in candidates):
        return default_idx
    except OSError:
      pass

    return candidates[0][0]
  finally:
    audio.terminate()


class AudioCapture(threading.Thread):
  def __init__(self,
               rate: int,
               channels: int,
               packet_time: float,
               preferred_device: Optional[str]):
    super().__init__(daemon=True)
    self.rate = rate
    self.channels = channels
    self.packet_time = packet_time
    self.chunk_size = max(1, int(packet_time * rate))
    self.preferred_device = preferred_device

    self._stop_event = threading.Event()
    self._latest: deque[bytes] = deque(maxlen=4)
    self._stream = None
    self._audio = None
    self.available = False
    self._chunk_queue: deque[Tuple[float, bytes]] = deque()
    self._queue_lock = threading.Lock()

  def run(self) -> None:
    if not HAS_PYAUDIO:
      return

    while not self._stop_event.is_set():
      if self._stream is None:
        if not self._open_stream():
          self._stop_event.wait(timeout=2.0)  # Responsive to stop signal
          continue

      try:
        data = self._stream.read(self.chunk_size, exception_on_overflow=False)
        now = time.time()
        self.available = True
        self._latest.append(data)
        with self._queue_lock:
          self._chunk_queue.append((now, data))
      except Exception:
        self.available = False
        self._close_stream()
        self._stop_event.wait(timeout=1.0)  # Responsive to stop signal

  def latest_chunk(self) -> Optional[bytes]:
    return self._latest[-1] if self._latest else None

  def stop(self) -> None:
    self._stop_event.set()
    self.join(timeout=1.0)
    self._close_stream()

  def drain_chunks(self) -> List[Tuple[float, bytes]]:
    if not HAS_PYAUDIO:
      return []
    with self._queue_lock:
      items = list(self._chunk_queue)
      self._chunk_queue.clear()
    return items

  def _open_stream(self) -> bool:
    audio = None
    stream = None
    try:
      device_index = _select_audio_input(self.preferred_device)
      if device_index is None:
        return False

      audio = pyaudio.PyAudio()
      stream = audio.open(format=pyaudio.paInt16,
                         channels=self.channels,
                         rate=self.rate,
                         frames_per_buffer=self.chunk_size,
                         input=True,
                         input_device_index=device_index)
      # Only assign to instance variables if successful
      self._audio = audio
      self._stream = stream
      return True
    except Exception:
      # Clean up local variables if they exist
      if stream is not None:
        try:
          stream.close()
        except Exception:
          pass
      if audio is not None:
        try:
          audio.terminate()
        except Exception:
          pass
      # Also clean up any instance variables that might be set
      self._close_stream()
      return False

  def _close_stream(self) -> None:
    if self._stream is not None:
      try:
        if self._stream.is_active():
          self._stream.stop_stream()
        self._stream.close()
      except Exception:
        pass
      finally:
        self._stream = None

    if self._audio is not None:
      try:
        self._audio.terminate()
      except Exception:
        pass
      finally:
        self._audio = None


class WebcamDaemon:
  def __init__(self) -> None:
    self.params = Params()
    self.device = DEFAULT_DEVICE
    self.target_width = DEFAULT_WIDTH - (DEFAULT_WIDTH % 2)
    self.target_height = DEFAULT_HEIGHT - (DEFAULT_HEIGHT % 2)
    self.fps = DEFAULT_FPS if DEFAULT_FPS > 0 else 20.0
    self.rga_pool: Optional[RGAPool] = None

    self.vipc = VisionIpcServer("webcamd")
    self.pm = messaging.PubMaster(['driverCameraState'])
    self.voice_pm = messaging.PubMaster(['voiceAudioChunk'])

    self.cap = None
    self.frame_id = 0
    self.audio_sequence = 0
    
    # Frame ID persistence across daemon restarts
    self._load_persistent_frame_id()
    
    # Memory pressure detection
    self._memory_pressure_threshold = 0.85  # 85% memory usage threshold
    self._last_memory_check = 0.0
    self._memory_check_interval = 5.0  # Check memory every 5 seconds

    self.audio_capture: Optional[AudioCapture] = None
    if HAS_PYAUDIO:
      self.audio_capture = AudioCapture(
        rate=DEFAULT_AUDIO_RATE,
        channels=DEFAULT_AUDIO_CHANNELS,
        packet_time=DEFAULT_AUDIO_PACKET_TIME,
        preferred_device=DEFAULT_AUDIO_DEVICE,
      )
      self.audio_capture.start()

    if not self._open_camera():
      raise RuntimeError(f"Unable to open driver webcam at {self.device}")

    self.params.put_bool(PARAM_KEY_VIDEO, True)
    self.params.put_bool(PARAM_KEY_AUDIO, bool(self.audio_capture and self.audio_capture.available))

  def _load_persistent_frame_id(self):
    """Load persistent frame ID from params to maintain continuity across restarts."""
    try:
      frame_id_str = self.params.get("WebcamFrameId", "0")
      self.frame_id = max(0, int(frame_id_str))
      print(f"📊 Loaded persistent frame ID: {self.frame_id}")
    except Exception as e:
      print(f"⚠️ Failed to load persistent frame ID: {e}")
      self.frame_id = 0

  def _save_persistent_frame_id(self):
    """Save current frame ID to params for persistence across restarts."""
    try:
      self.params.put("WebcamFrameId", str(self.frame_id))
    except Exception as e:
      print(f"⚠️ Failed to save persistent frame ID: {e}")

  def _check_memory_pressure(self) -> bool:
    """Check if system is under memory pressure."""
    current_time = time.time()
    if current_time - self._last_memory_check < self._memory_check_interval:
      return False  # Don't check too frequently
    
    self._last_memory_check = current_time
    
    try:
      # Read memory usage from /proc/meminfo
      with open('/proc/meminfo', 'r') as f:
        meminfo = f.read()
      
      # Parse memory values
      mem_total = 0
      mem_available = 0
      
      for line in meminfo.split('\n'):
        if line.startswith('MemTotal:'):
          mem_total = int(line.split()[1]) * 1024  # Convert to bytes
        elif line.startswith('MemAvailable:'):
          mem_available = int(line.split()[1]) * 1024  # Convert to bytes
      
      if mem_total > 0:
        memory_usage = 1.0 - (mem_available / mem_total)
        if memory_usage > self._memory_pressure_threshold:
          print(f"⚠️ Memory pressure detected: {memory_usage:.1%} usage")
          return True
    except Exception as e:
      print(f"⚠️ Memory pressure check failed: {e}")
    
    return False

  def _cleanup_rga_resources(self):
    """Clean up RGA pool resources in error conditions."""
    try:
      # Release any cached RGA buffers
      rga_pool = get_rga_pool()
      if hasattr(rga_pool, 'clear'):
        rga_pool.clear()
        print("🧹 RGA pool cleared")
    except Exception as e:
      print(f"⚠️ RGA cleanup failed: {e}")

  def _handle_memory_pressure(self):
    """Handle memory pressure by cleaning up resources."""
    print("🧹 Handling memory pressure...")
    
    # Clean up RGA resources
    self._cleanup_rga_resources()
    
    # Force garbage collection
    import gc
    gc.collect()
    
    print("✅ Memory pressure handled")

  def run(self) -> None:
    rk = Ratekeeper(self.fps, warning=False)
    consecutive_failures = 0
    reconnect_attempts = 0

    try:
      while True:
        # Check for memory pressure periodically
        if self._check_memory_pressure():
          self._handle_memory_pressure()
        
        ok, frame = self.cap.read()
        if not ok or frame is None:
          consecutive_failures += 1
          if consecutive_failures > 30:
            cloudlog.error("Driver webcam stream lost after %d failures", consecutive_failures)
            self.params.put_bool(PARAM_KEY_VIDEO, False)

            # Attempt reconnection with exponential backoff
            if self.cap is not None:
              self.cap.release()
              self.cap = None

            backoff = min(2.0 ** reconnect_attempts, 30.0)  # Max 30 seconds
            cloudlog.warning("Attempting webcam reconnection in %.1f seconds (attempt %d)", backoff, reconnect_attempts + 1)
            time.sleep(backoff)

            if self._open_camera():
              cloudlog.info("Webcam reconnected successfully")
              self.params.put_bool(PARAM_KEY_VIDEO, True)
              consecutive_failures = 0
              reconnect_attempts = 0
              continue
            else:
              reconnect_attempts += 1
              if reconnect_attempts >= 10:
                raise RuntimeError("Driver webcam reconnection failed after 10 attempts")
              continue

          time.sleep(0.05)  # Longer sleep to avoid tight loop
          continue

        consecutive_failures = 0
        reconnect_attempts = 0  # Reset on successful frame
        self._publish_frame(frame)
        
        # Update frame ID
        self.frame_id += 1
        
        # Save persistent frame ID periodically
        if self.frame_id % 100 == 0:  # Every 100 frames
          self._save_persistent_frame_id()

        if self.audio_capture:
          self.params.put_bool(PARAM_KEY_AUDIO, self.audio_capture.available)
          self._flush_audio_chunks()

        rk.keep_time()
    finally:
      self._cleanup()

  def _publish_frame(self, frame: np.ndarray) -> None:
    if MIRROR_FRAME:
      frame = cv2.flip(frame, 1)

    timestamp_ns = int(time.time() * 1e9)
    nv12 = self._bgr_to_nv12(frame, (self.target_width, self.target_height))

    self.vipc.send(
      VisionStreamType.VISION_STREAM_DRIVER,
      nv12,
      self.frame_id,
      timestamp_ns,
      timestamp_ns,
    )

    msg = messaging.new_message('driverCameraState', valid=True)
    state = msg.driverCameraState
    state.frameId = self.frame_id
    state.frameIdSensor = self.frame_id
    state.timestampSof = timestamp_ns
    state.timestampEof = timestamp_ns
    state.sensor = log.FrameData.ImageSensor.unknown
    state.transform = [1., 0., 0., 0., 1., 0., 0., 0., 1.]

    self.pm.send('driverCameraState', msg)
    self.frame_id += 1

  def _flush_audio_chunks(self) -> None:
    if not self.audio_capture:
      return
    for chunk_ts, chunk in self.audio_capture.drain_chunks():
      timestamp_ns = int(chunk_ts * 1e9)
      self._publish_audio_chunk(timestamp_ns, chunk)

  def _publish_audio_chunk(self, timestamp_ns: int, chunk: bytes) -> None:
    msg = messaging.new_message('voiceAudioChunk', valid=True)
    chunk_msg = msg.voiceAudioChunk
    chunk_msg.timestamp = timestamp_ns
    chunk_msg.sampleRate = DEFAULT_AUDIO_RATE
    chunk_msg.sampleWidth = 2
    chunk_msg.channels = DEFAULT_AUDIO_CHANNELS
    chunk_msg.sequenceId = self.audio_sequence
    chunk_msg.chunk = chunk
    self.voice_pm.send('voiceAudioChunk', msg)
    self.audio_sequence += 1

  def _open_camera(self) -> bool:
    for dev in self._candidate_devices():
      if not dev:
        continue
      cap = cv2.VideoCapture(dev, cv2.CAP_V4L2)
      if not cap.isOpened():
        continue
      if self._configure_camera(cap):
        self.cap = cap
        if dev != self.device:
          print(f"✅ Webcam fallback selected: {dev} (requested {self.device})")
          self.device = dev
        self._init_rga_pool()
        return True
      cap.release()

    self.cap = None
    attempted = [d for d in self._candidate_devices() if d]
    summary = ', '.join(attempted) if attempted else 'no devices'
    print(f"❌ Unable to configure any USB webcam (checked {summary})")
    return False

  def _candidate_devices(self) -> List[str]:
    candidates: List[str] = []
    if self.device and os.path.exists(self.device):
      candidates.append(self.device)

    for node in sorted(glob.glob("/dev/video*")):
      if node not in candidates:
        candidates.append(node)

    return candidates or [self.device]

  def _configure_camera(self, cap: cv2.VideoCapture) -> bool:
    format_candidates: List[Tuple[str, int]] = [
      ("NV12", cv2.VideoWriter_fourcc('N', 'V', '1', '2')),
      ("MJPG", cv2.VideoWriter_fourcc('M', 'J', 'P', 'G')),
      ("YUYV", cv2.VideoWriter_fourcc('Y', 'U', 'Y', 'V')),
      ("H264", cv2.VideoWriter_fourcc('H', '2', '6', '4')),
      ("DEFAULT", 0),
    ]

    resolution_candidates: List[Tuple[int, int]] = []
    if DEFAULT_WIDTH > 0 and DEFAULT_HEIGHT > 0:
      resolution_candidates.append((DEFAULT_WIDTH, DEFAULT_HEIGHT))
    resolution_candidates.extend([(1280, 720), (960, 540), (854, 480), (640, 480)])

    fps_candidates = [fps for fps in (DEFAULT_FPS, 30.0, 25.0, 20.0, 15.0) if fps and fps > 0]

    applied_format = "UNKNOWN"
    for name, fourcc in format_candidates:
      if fourcc != 0:
        cap.set(cv2.CAP_PROP_FOURCC, fourcc)
        actual = int(cap.get(cv2.CAP_PROP_FOURCC))
        if actual != fourcc:
          continue
      applied_format = name
      break

    chosen_width, chosen_height = 0, 0
    for width, height in resolution_candidates:
      cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
      cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
      actual_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
      actual_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
      if actual_w > 0 and actual_h > 0:
        chosen_width, chosen_height = actual_w, actual_h
        break

    if chosen_width == 0 or chosen_height == 0:
      chosen_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or DEFAULT_WIDTH
      chosen_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or DEFAULT_HEIGHT

    chosen_fps = 0.0
    for fps in fps_candidates:
      cap.set(cv2.CAP_PROP_FPS, fps)
      actual = float(cap.get(cv2.CAP_PROP_FPS))
      if actual > 0:
        chosen_fps = actual
        break

    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    if chosen_width <= 0 or chosen_height <= 0:
      return False

    self.target_width = max(2, chosen_width - (chosen_width % 2))
    self.target_height = max(2, chosen_height - (chosen_height % 2))
    if chosen_fps > 0:
      self.fps = chosen_fps

    print(f"🎥 Webcam configured: {self.target_width}x{self.target_height} @ {self.fps:.1f}fps (format={applied_format})")

    self.vipc.create_buffers(
      VisionStreamType.VISION_STREAM_DRIVER,
      20,
      self.target_width,
      self.target_height,
    )
    self.vipc.start_listener()
    return True

  def _init_rga_pool(self) -> None:
    try:
      self.rga_pool = RGAPool(self.target_width, self.target_height, VisionStreamType.VISION_STREAM_DRIVER)
    except Exception as e:
      self.rga_pool = None
      print(f"⚠️ Webcam RGA initialization failed, falling back to software conversion: {e}")

  def _bgr_to_nv12(self, frame: np.ndarray, target_size: tuple[int, int]) -> bytes:
    frame_proc = frame
    if frame.shape[1] != target_size[0] or frame.shape[0] != target_size[1]:
      frame_proc = cv2.resize(frame_proc, target_size)

    if self.rga_pool is not None:
      try:
        self.rga_pool.set_input_array(frame_proc, RgaSURF_FORMAT.RK_FORMAT_BGR_888)
        output = self.rga_pool.get_output(target_size[0], target_size[1], RgaSURF_FORMAT.RK_FORMAT_YCbCr_420_SP)
        if output.valid:
          return output.to_numpy().tobytes()
      except Exception as e:
        print(f"⚠️ RGA conversion failed, falling back to software path: {e}")

    yuv = cv2.cvtColor(frame_proc, cv2.COLOR_BGR2YUV_I420)
    h, w = target_size

    y_plane = yuv[:h, :]
    u_plane = yuv[h:h + h // 4, :w // 2]
    v_plane = yuv[h + h // 4:h + h // 2, :w // 2]

    u_flat = u_plane.reshape(-1)
    v_flat = v_plane.reshape(-1)
    uv_interleaved = np.empty(u_flat.size + v_flat.size, dtype=np.uint8)
    uv_interleaved[0::2] = u_flat
    uv_interleaved[1::2] = v_flat

    return np.concatenate([y_plane.flatten(), uv_interleaved]).tobytes()

  def _cleanup(self) -> None:
    print("🧹 WebcamD cleanup...")
    
    # Save persistent frame ID
    self._save_persistent_frame_id()
    
    # Clean up RGA resources
    self._cleanup_rga_resources()
    
    if self.cap is not None:
      self.cap.release()
      self.cap = None
    self.params.put_bool(PARAM_KEY_VIDEO, False)
    if self.audio_capture:
      self.audio_capture.stop()
      self.params.put_bool(PARAM_KEY_AUDIO, False)
    
    print("✅ WebcamD cleanup complete")


def main() -> None:
  # Run on little cores (A55) - webcam/voice capture, support function
  config_realtime_process(LITTLE_CORES, 5)
  daemon = WebcamDaemon()
  daemon.run()


if __name__ == "__main__":
  main()
