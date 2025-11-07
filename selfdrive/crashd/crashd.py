#!/usr/bin/env python3
from __future__ import annotations

import json
import math
import shutil
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Deque, List, Optional

import cereal.messaging as messaging
from cereal import log
from msgq.visionipc import VisionIpcClient, VisionStreamType
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.common.realtime import configure_recorder_process
from openpilot.system.hardware.hw import Paths
from openpilot.system.loggerd import deleter
from openpilot.system.loggerd.xattr_cache import setxattr
from openpilot.selfdrive.plated.rga import PlateRGAInterface
from openpilot.selfdrive.recording.encode_buffer import EncodePacketBuffer, EncodePacket
from openpilot.selfdrive.recording.overlay import generate_overlay_image
from openpilot.selfdrive.recording.health import RecorderHeartbeat

try:
  import cv2
  import numpy as np
except ImportError:
  cv2 = None
  np = None

ACCEL_G = 9.80665
STREAM_UI = 'recordingUiPackets'
STREAM_ROAD = 'recordingRoadPackets'
MAX_SEGMENTS_TO_COPY = 6


@dataclass
class ImuSample:
  timestamp: float
  accel_g: float


@dataclass
class CrashEvent:
  trigger_time: float
  peak_g: float
  peak_jerk: float
  v_ego: float

class CrashDetector:
  def __init__(self, accel_threshold_g: float, jerk_threshold_g: float, min_speed_mps: float):
    self.accel_threshold_g = accel_threshold_g
    self.jerk_threshold_g = jerk_threshold_g
    self.min_speed = min_speed_mps
    self.samples: Deque[ImuSample] = deque(maxlen=500)
    self.last_sample: Optional[ImuSample] = None

  def update(self, timestamp: float, accel_g: float, v_ego: float) -> Optional[CrashEvent]:
    sample = ImuSample(timestamp, accel_g)
    self.samples.append(sample)

    jerk_g = 0.0
    if self.last_sample:
      dt = max(1e-3, sample.timestamp - self.last_sample.timestamp)
      jerk_g = (sample.accel_g - self.last_sample.accel_g) / dt
    self.last_sample = sample

    if v_ego < self.min_speed:
      return None

    if sample.accel_g >= self.accel_threshold_g and abs(jerk_g) >= self.jerk_threshold_g:
      peak = max(s.accel_g for s in self.samples)
      return CrashEvent(trigger_time=timestamp, peak_g=peak, peak_jerk=jerk_g, v_ego=v_ego)

    return None


class CrashRecorder:
  def __init__(self):
    self.params = Params()
    self.poller = messaging.SubMaster(['accelerometer', 'carState', 'selfdriveState', 'eopPlateOverlay', STREAM_UI, STREAM_ROAD])
    self.packet_buffer = EncodePacketBuffer(max_duration_s=self._get_float_param("CrashdPreBufferSeconds", 60.0))
    self.post_window_s = self._get_float_param("CrashdPostBufferSeconds", 60.0)
    accel_thresh = self._get_float_param("CrashdAccelThresholdGs", 2.5)
    jerk_thresh = self._get_float_param("CrashdJerkThresholdGs", 1.0)
    min_speed = self._get_float_param("CrashdMinSpeedMS", 0.5)
    self.detector = CrashDetector(accel_thresh, jerk_thresh, min_speed)
    self.post_active = False
    self.post_end_time = 0.0
    self.pending_event: Optional[CrashEvent] = None
    self.pre_clip_packets: List[EncodePacket] = []
    self.post_clip_packets: List[EncodePacket] = []
    self.plate_interface = PlateRGAInterface()
    self.latest_plate_bbox: Optional[tuple[int, int, int, int]] = None
    self.latest_plate_conf = 0.0
    self.latest_plate_frame_size: Optional[tuple[int, int]] = None
    self.last_sdstate: Optional[log.SelfdriveState] = None
    self.last_carstate: Optional[log.CarState] = None
    self.vipc_client: Optional[VisionIpcClient] = None
    self.storage_root = Path(Paths.external_record_root()) / "crashd"
    self.storage_root.mkdir(parents=True, exist_ok=True)
    self.last_packet_stream = STREAM_ROAD
    self.last_packet_mono = 0.0
    self.heartbeat = RecorderHeartbeat("crashd")

  def _get_float_param(self, key: str, default: float) -> float:
    try:
      val = self.params.get(key)
      return float(val) if val is not None else default
    except Exception:
      return default

  def _accel_from_message(self, accel_msg: log.Event.Accelerometer) -> Optional[float]:
    if accel_msg is None or not accel_msg.valid:
      return None
    vec = accel_msg.accelerometer.acceleration.v
    if len(vec) < 3:
      return None
    mag = math.sqrt(vec[0] ** 2 + vec[1] ** 2 + vec[2] ** 2)
    return mag / ACCEL_G

  def _handle_event(self, event: CrashEvent) -> None:
    cloudlog.event(
      "crashd.trigger",
      peak_g=event.peak_g,
      peak_jerk=event.peak_jerk,
      v_ego=event.v_ego,
      trigger_time=event.trigger_time,
    )
    self.pending_event = event
    self.post_active = True
    self.post_end_time = time.monotonic() + self.post_window_s
    self.pre_clip_packets = self.packet_buffer.snapshot()
    self.post_clip_packets = []

  def _finalize_event(self) -> None:
    if not self.pending_event:
      return

    pre_chunks = len(self.pre_clip_packets)
    post_chunks = len(self.post_clip_packets)
    cloudlog.event(
      "crashd.saved_event",
      pre_chunks=pre_chunks,
      post_chunks=post_chunks,
      peak_g=self.pending_event.peak_g,
      peak_jerk=self.pending_event.peak_jerk,
      v_ego=self.pending_event.v_ego,
    )

    event = self.pending_event
    event_dir = self._create_event_directory(event)
    clip_path = self._write_video_clip(event_dir)
    plate_path = self._capture_plate_snapshot(event_dir, event)
    segments_dir = self._copy_route_segments(event_dir)
    metadata = self._write_metadata(event_dir, event, plate_path, clip_path, segments_dir)
    self._write_last_event_summary(metadata, event_dir)

    self.pending_event = None
    self.post_active = False
    self.post_clip_packets = []
    self.pre_clip_packets = []

  def _create_event_directory(self, event: CrashEvent) -> Path:
    timestamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime(event.trigger_time))
    event_dir = self.storage_root / timestamp
    event_dir.mkdir(parents=True, exist_ok=True)
    self._mark_preserved(event_dir)
    return event_dir

  def _ensure_vipc_client(self) -> None:
    if self.vipc_client is None:
      try:
        self.vipc_client = VisionIpcClient("camerad", VisionStreamType.VISION_STREAM_ROAD, True)
        self.vipc_client.connect(True)
      except Exception:
        self.vipc_client = None

  def _recv_latest_frame(self) -> Optional['VisionBuf']:
    self._ensure_vipc_client()
    if self.vipc_client is None:
      return None
    for _ in range(3):
      buf = self.vipc_client.recv()
      if buf is not None:
        return buf
      time.sleep(0.02)
    return None

  def _nv12_to_bgr(self, buf) -> Optional['np.ndarray']:
    if cv2 is None or np is None:
      return None
    try:
      height = buf.height
      width = buf.width
      stride = buf.stride
      frame = np.frombuffer(buf.data, dtype=np.uint8, count=int(stride * height * 3 / 2))
      frame = frame.reshape((-1, stride))
      frame = frame[:height * 3 // 2, :width]
      bgr = cv2.cvtColor(frame, cv2.COLOR_YUV2BGR_NV12)
      return bgr
    except Exception:
      return None

  def _capture_plate_snapshot(self, event_dir: Path, event: CrashEvent) -> Optional[str]:
    if self.latest_plate_bbox is None:
      return None
    buf = self._recv_latest_frame()
    if buf is None:
      return None
    bgr = self._nv12_to_bgr(buf)
    if bgr is None:
      return None

    x1, y1, x2, y2 = self.latest_plate_bbox
    crop = self.plate_interface.crop_and_resize(bgr, (x1, y1, x2, y2), (320, 160))
    if crop.size == 0 or cv2 is None:
      return None

    speed_text = f"Speed: {event.v_ego * 3.6:.1f} km/h"
    g_text = f"Peak G: {event.peak_g:.2f}"
    cv2.putText(crop, speed_text, (6, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
    cv2.putText(crop, g_text, (6, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
    plate_path = event_dir / "plate_zoom.jpg"
    cv2.imwrite(str(plate_path), crop)
    return str(plate_path)

  def _write_video_clip(self, event_dir: Path) -> Optional[str]:
    packets = []
    if self.pre_clip_packets:
      packets.extend(self.pre_clip_packets)
    if self.post_clip_packets:
      packets.extend(self.post_clip_packets)
    if not packets:
      return None
    clip_path = event_dir / "clip.h265"
    EncodePacketBuffer.write_clip(packets, clip_path)
    return str(clip_path)

  def _write_metadata(self, event_dir: Path, event: CrashEvent, plate_path: Optional[str],
                      clip_path: Optional[str], segments_dir: Optional[str]) -> dict:
    sdstate = self.last_sdstate
    carstate = self.poller['carState'].carState if self.poller.recv_frame['carState'] > 0 else None
    gas_val = float(getattr(carstate, "gas", getattr(self.last_carstate, "gas", 0.0)) or 0.0)
    brake_val = float(getattr(carstate, "brake", getattr(self.last_carstate, "brake", 0.0)) or 0.0)
    steer_torque = float(getattr(carstate, "steeringTorque", getattr(self.last_carstate, "steeringTorque", 0.0)) or 0.0)
    metadata = {
      "trigger_time": event.trigger_time,
      "peak_g": event.peak_g,
      "peak_jerk": event.peak_jerk,
      "v_ego_mps": event.v_ego,
      "plate_confidence": self.latest_plate_conf,
      "plate_bbox": self.latest_plate_bbox,
      "plate_frame_size": self.latest_plate_frame_size,
      "plate_image": plate_path,
      "video_clip": clip_path,
      "video_stream": self.last_packet_stream,
      "storage_root": str(self.storage_root),
      "route": self._current_route_name(),
      "openpilot_enabled": bool(sdstate.enabled) if sdstate else False,
      "openpilot_active": bool(sdstate.active) if sdstate else False,
      "openpilot_state": int(sdstate.state) if sdstate else int(log.SelfdriveState.OpenpilotState.disabled),
      "driver_steering_override": bool(carstate.steeringPressed) if carstate else bool(self.last_carstate and self.last_carstate.steeringPressed),
      "driver_gas_override": bool(carstate.gasPressed) if carstate else bool(self.last_carstate and self.last_carstate.gasPressed),
      "driver_brake_override": bool(carstate.brakePressed) if carstate else bool(self.last_carstate and self.last_carstate.brakePressed),
      "gas_fraction": gas_val,
      "brake_fraction": brake_val,
      "steering_torque_nm": steer_torque,
    }
    if segments_dir:
      metadata["segments_dir"] = segments_dir
    overlay_path = event_dir / "telemetry_overlay.png"
    try:
      generate_overlay_image(metadata, overlay_path)
      metadata["telemetry_overlay"] = str(overlay_path)
    except Exception:
      cloudlog.exception("crashd telemetry overlay failure")
    try:
      (event_dir / "metadata.json").write_text(json.dumps(metadata, indent=2))
    except Exception:
      cloudlog.exception("crashd metadata write failure")
    return metadata

  def run(self) -> None:
    pre_window = self.packet_buffer.max_duration_ns / 1e9
    cloudlog.info("crashd armed (pre-buffer=%.1fs post-buffer=%.1fs)",
                  pre_window, self.post_window_s)

    while True:
      self.poller.update(100)

      self._update_plate_overlay()
      self._consume_packets()
      if self.poller.updated['selfdriveState']:
        self.last_sdstate = self.poller['selfdriveState'].selfdriveState
      if self.poller.updated['carState']:
        self.last_carstate = self.poller['carState'].carState

      if not self.poller.updated['accelerometer']:
        continue

      accel_g = self._accel_from_message(self.poller['accelerometer'])
      if accel_g is None:
        continue

      v_ego = self.poller['carState'].carState.vEgo if self.poller.updated['carState'] else 0.0
      timestamp = time.monotonic()

      event = self.detector.update(timestamp, accel_g, v_ego)
      if event and not self.post_active:
        self._handle_event(event)

      if self.post_active:
        if time.monotonic() >= self.post_end_time:
          self._finalize_event()
      # TODO: integrate actual encoded chunks from annotated renderer + encoder.

      self._publish_health()
      time.sleep(0.01)

  def _consume_packets(self) -> None:
    packet_msg = None
    if self.poller.updated[STREAM_UI]:
      packet_msg = self.poller[STREAM_UI]
      self.last_packet_stream = STREAM_UI
    elif self.poller.updated[STREAM_ROAD]:
      packet_msg = self.poller[STREAM_ROAD]
      self.last_packet_stream = STREAM_ROAD
    if packet_msg is None:
      return
    packet = self.packet_buffer.append(packet_msg)
    self.last_packet_mono = time.monotonic()
    if self.post_active:
      self.post_clip_packets.append(packet)

  def _update_plate_overlay(self) -> None:
    if not self.poller.updated['eopPlateOverlay']:
      return
    try:
      overlay = self.poller['eopPlateOverlay'].eopPlateOverlay
      detections = overlay.detections
      if len(detections) == 0:
        return
      best_det = max(detections, key=lambda d: d.confidence)
      width = max(1, overlay.frameWidth)
      height = max(1, overlay.frameHeight)
      bbox = (
        int(best_det.bboxX1 * width),
        int(best_det.bboxY1 * height),
        int(best_det.bboxX2 * width),
        int(best_det.bboxY2 * height),
      )
      self.latest_plate_bbox = bbox
      self.latest_plate_conf = float(best_det.confidence)
      self.latest_plate_frame_size = (width, height)
    except Exception:
      cloudlog.exception("crashd plate overlay parse failure")

  def _publish_health(self) -> None:
    now = time.monotonic()
    lag = max(0.0, now - self.last_packet_mono) if self.last_packet_mono > 0 else -1.0
    self.heartbeat.publish(
      recording=self.post_active,
      packet_lag=lag,
      stream=self.last_packet_stream,
      error="",
      storage_ok=self._storage_ok(),
    )

  def _storage_ok(self) -> bool:
    try:
      return self.params.get_bool("ExternalStoragePresent")
    except Exception:
      return True

  def _mark_preserved(self, event_dir: Path) -> None:
    try:
      setxattr(str(event_dir), deleter.PRESERVE_ATTR_NAME, deleter.PRESERVE_ATTR_VALUE)
    except Exception:
      cloudlog.exception("crashd preserve flag failure")

  def _current_route_name(self) -> Optional[str]:
    try:
      route = self.params.get("CurrentRoute")
      if route is None:
        return None
      return route.decode() if isinstance(route, bytes) else str(route)
    except Exception:
      return None

  def _copy_route_segments(self, event_dir: Path) -> Optional[str]:
    if not self._copy_segments_enabled():
      return None
    route = self._current_route_name()
    if not route:
      return None
    log_root = Path(Paths.log_root())
    if not log_root.exists():
      return None
    segment_dirs = sorted(log_root.glob(f"{route}--*"))
    if not segment_dirs:
      return None
    dest_root = event_dir / "segments"
    dest_root.mkdir(parents=True, exist_ok=True)
    selected = segment_dirs[-MAX_SEGMENTS_TO_COPY:]

    def worker():
      for seg in selected:
        if not seg.is_dir():
          continue
        dest = dest_root / seg.name
        try:
          shutil.copytree(seg, dest, dirs_exist_ok=True)
        except Exception:
          cloudlog.exception(f"crashd route segment copy failure for {seg}")

    threading.Thread(target=worker, daemon=True).start()
    return str(dest_root)

  def _copy_segments_enabled(self) -> bool:
    try:
      return self.params.get_bool("CrashdCopySegments")
    except Exception:
      return True

  def _write_last_event_summary(self, metadata: dict, event_dir: Path) -> None:
    summary = {
      "timestamp": metadata.get("trigger_time", 0.0),
      "route": metadata.get("route"),
      "event_dir": str(event_dir),
      "clip": metadata.get("video_clip"),
      "segments_dir": metadata.get("segments_dir"),
    }
    try:
      self.params.put("LastCrashEvent", json.dumps(summary))
    except Exception:
      cloudlog.exception("crashd last event write failure")


def main() -> None:
  try:
    configure_recorder_process(priority=1)
    recorder = CrashRecorder()
    recorder.run()
  except KeyboardInterrupt:
    pass


if __name__ == "__main__":
  main()
