#!/usr/bin/env python3
from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional
import json
import shutil
import threading

import cereal.messaging as messaging
from cereal import car, log
from msgq.visionipc import VisionIpcClient, VisionStreamType
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.selfdrive.plated.rga import PlateRGAInterface
from openpilot.selfdrive.recording.encode_buffer import EncodePacketBuffer, EncodePacket
from openpilot.system.loggerd import deleter
from openpilot.system.loggerd.xattr_cache import setxattr
from openpilot.system.hardware.hw import Paths
from openpilot.selfdrive.recording.health import RecorderHeartbeat
from openpilot.selfdrive.recording.overlay import generate_overlay_image

try:
  import cv2
  import numpy as np
except ImportError:
  cv2 = None
  np = None

ALT_BUTTON = car.CarState.ButtonEvent.Type.altButton2
STREAM_UI = 'recordingUiPackets'
STREAM_ROAD = 'recordingRoadPackets'
ACCEL_G = 9.80665
MAX_SEGMENTS_TO_COPY = 6


@dataclass
class SnapEvent:
  trigger_time: float
  v_ego: float


class SnapRecorder:
  def __init__(self) -> None:
    self.params = Params()
    self.poller = messaging.SubMaster(['carState', 'selfdriveState', 'eopPlateOverlay', STREAM_UI, STREAM_ROAD])
    self.packet_buffer = EncodePacketBuffer(max_duration_s=self._get_float_param("SnapdPreBufferSeconds", 60.0))
    self.post_window_s = self._get_float_param("SnapdPostBufferSeconds", 60.0)
    self.post_active = False
    self.post_end_time = 0.0
    self.pending_event: Optional[SnapEvent] = None
    self.pre_clip_packets: List[EncodePacket] = []
    self.post_clip_packets: List[EncodePacket] = []
    self.plate_interface = PlateRGAInterface()
    self.latest_plate_bbox: Optional[tuple[int, int, int, int]] = None
    self.latest_plate_conf = 0.0
    self.latest_plate_frame_size: Optional[tuple[int, int]] = None
    self.last_sdstate: Optional[log.SelfdriveState] = None
    self.last_carstate: Optional[log.CarState] = None
    self.vipc_client: Optional[VisionIpcClient] = None
    self.storage_root = Path(self._external_root()) / "snapd"
    self.storage_root.mkdir(parents=True, exist_ok=True)
    self.last_packet_stream = STREAM_ROAD
    self.latest_accel_mps2 = 0.0
    self.latest_accel_g = 0.0
    self.last_packet_mono = 0.0
    self.heartbeat = RecorderHeartbeat("snapd")

  def _external_root(self) -> str:
    from openpilot.system.hardware.hw import Paths
    return Paths.external_record_root()

  def _get_float_param(self, key: str, default: float) -> float:
    try:
      val = self.params.get(key)
      return float(val) if val is not None else default
    except Exception:
      return default

  def run(self) -> None:
    cloudlog.info("snapd armed (pre-buffer=%.1fs post-buffer=%.1fs)",
                  self.packet_buffer.max_duration_ns / 1e9, self.post_window_s)
    while True:
      self.poller.update(100)
      self._update_plate_overlay()
      self._consume_packets()
      if self.poller.updated['selfdriveState']:
        self.last_sdstate = self.poller['selfdriveState'].selfdriveState
      if self.poller.updated['carState']:
        self.last_carstate = self.poller['carState'].carState
        self._check_button_events(self.last_carstate)
        self._update_accel_from_carstate(self.last_carstate)
      if self.post_active and time.monotonic() >= self.post_end_time:
        self._finalize_event()
      self._publish_health()
      time.sleep(0.01)

  def _check_button_events(self, cs: log.CarState) -> None:
    if self.post_active:
      return
    for event in cs.buttonEvents:
      if event.type == ALT_BUTTON and event.pressed:
        self._start_snapshot(cs)
        break

  def _start_snapshot(self, cs: log.CarState) -> None:
    if not self.params.get_bool("RecordersEnabled") or not self.params.get_bool("ExternalStoragePresent"):
      cloudlog.warning("snapd trigger ignored (recorders disabled or storage missing)")
      return
    self.pending_event = SnapEvent(trigger_time=time.time(), v_ego=cs.vEgo)
    self.pre_clip_packets = self.packet_buffer.snapshot()
    self.post_clip_packets = []
    self.post_active = True
    self.post_end_time = time.monotonic() + self.post_window_s
    cloudlog.event("snapd.trigger", trigger_time=self.pending_event.trigger_time, v_ego=self.pending_event.v_ego)

  def _finalize_event(self) -> None:
    if not self.pending_event:
      return
    event = self.pending_event
    event_dir = self._create_event_directory(event.trigger_time)
    clip_path = self._write_video_clip(event_dir)
    plate_path = self._capture_plate_snapshot(event_dir, event)
    segments_dir = self._copy_route_segments(event_dir)
    self._write_metadata(event_dir, event, plate_path, clip_path, segments_dir)
    cloudlog.event("snapd.saved_event", v_ego=event.v_ego)
    self.pending_event = None
    self.post_active = False
    self.pre_clip_packets = []
    self.post_clip_packets = []

  def _create_event_directory(self, trigger_time: float) -> Path:
    timestamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime(trigger_time))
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

  def _recv_latest_frame(self):
    self._ensure_vipc_client()
    if self.vipc_client is None:
      return None
    for _ in range(3):
      buf = self.vipc_client.recv()
      if buf is not None:
        return buf
      time.sleep(0.02)
    return None

  def _nv12_to_bgr(self, buf):
    if cv2 is None or np is None:
      return None
    try:
      height = buf.height
      width = buf.width
      stride = buf.stride
      frame = np.frombuffer(buf.data, dtype=np.uint8, count=int(stride * height * 3 / 2))
      frame = frame.reshape((-1, stride))
      frame = frame[:height * 3 // 2, :width]
      return cv2.cvtColor(frame, cv2.COLOR_YUV2BGR_NV12)
    except Exception:
      return None

  def _capture_plate_snapshot(self, event_dir: Path, event: SnapEvent) -> Optional[str]:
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
    accel_text = f"Accel: {self.latest_accel_g:.2f} g"
    op_status = self._openpilot_status_string()
    overrides = self._override_string()
    cv2.putText(crop, speed_text, (6, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
    cv2.putText(crop, accel_text, (6, 42), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
    cv2.putText(crop, op_status, (6, 64), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
    cv2.putText(crop, overrides, (6, 86), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
    plate_path = event_dir / "plate_zoom.jpg"
    cv2.imwrite(str(plate_path), crop)
    return str(plate_path)

  def _write_video_clip(self, event_dir: Path) -> Optional[str]:
    packets: List[EncodePacket] = []
    if self.pre_clip_packets:
      packets.extend(self.pre_clip_packets)
    if self.post_clip_packets:
      packets.extend(self.post_clip_packets)
    if not packets:
      return None
    clip_path = event_dir / "clip.h265"
    EncodePacketBuffer.write_clip(packets, clip_path)
    return str(clip_path)

  def _write_metadata(self, event_dir: Path, event: SnapEvent, plate_path: Optional[str],
                      clip_path: Optional[str], segments_dir: Optional[str]) -> None:
    carstate = self.last_carstate
    sdstate = self.last_sdstate
    gas_val = float(getattr(carstate, "gas", getattr(self.last_carstate, "gas", 0.0)) or 0.0)
    brake_val = float(getattr(carstate, "brake", getattr(self.last_carstate, "brake", 0.0)) or 0.0)
    steer_torque = float(getattr(carstate, "steeringTorque", getattr(self.last_carstate, "steeringTorque", 0.0)) or 0.0)
    metadata = {
      "trigger_time": event.trigger_time,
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
      "openpilot_state_name": self._openpilot_status_string(),
      "driver_steering_override": bool(carstate.steeringPressed) if carstate else False,
      "driver_gas_override": bool(carstate.gasPressed) if carstate else False,
      "driver_brake_override": bool(carstate.brakePressed) if carstate else False,
      "gas_fraction": gas_val,
      "brake_fraction": brake_val,
      "steering_torque_nm": steer_torque,
      "accel_mps2": self.latest_accel_mps2,
      "accel_g": self.latest_accel_g,
    }
    if segments_dir:
      metadata["segments_dir"] = segments_dir
    overlay_path = event_dir / "telemetry_overlay.png"
    try:
      generate_overlay_image(metadata, overlay_path)
      metadata["telemetry_overlay"] = str(overlay_path)
    except Exception:
      cloudlog.exception("snapd telemetry overlay failure")
    try:
      (event_dir / "metadata.json").write_text(json.dumps(metadata, indent=2))
      self._write_last_event_summary(metadata, event_dir)
    except Exception:
      cloudlog.exception("snapd metadata write failure")

  def _update_plate_overlay(self) -> None:
    if not self.poller.updated['eopPlateOverlay']:
      return
    try:
      overlay = self.poller['eopPlateOverlay'].eopPlateOverlay
      detections = overlay.detections
      if len(detections) == 0:
        return
      best = max(detections, key=lambda d: d.confidence)
      width = max(1, overlay.frameWidth)
      height = max(1, overlay.frameHeight)
      bbox = (
        int(best.bboxX1 * width),
        int(best.bboxY1 * height),
        int(best.bboxX2 * width),
        int(best.bboxY2 * height),
      )
      self.latest_plate_bbox = bbox
      self.latest_plate_conf = float(best.confidence)
      self.latest_plate_frame_size = (width, height)
    except Exception:
      cloudlog.exception("snapd plate overlay parse failure")

  def _mark_preserved(self, event_dir: Path) -> None:
    try:
      setxattr(str(event_dir), deleter.PRESERVE_ATTR_NAME, deleter.PRESERVE_ATTR_VALUE)
    except Exception:
      cloudlog.exception("snapd preserve flag failure")

  def _current_route_name(self) -> Optional[str]:
    try:
      route = self.params.get("CurrentRoute")
      if route is None:
        return None
      return route.decode() if isinstance(route, bytes) else str(route)
    except Exception:
      return None

  def _copy_route_segments(self, event_dir: Path) -> Optional[str]:
    route = self._current_route_name()
    if not self._copy_segments_enabled():
      return None
    if not route:
      return None
    log_root = Path(Paths.log_root())
    if not log_root.exists():
      cloudlog.warning("snapd route copy skipped (log root missing)")
      return None
    segment_dirs = sorted(log_root.glob(f"{route}--*"))
    if not segment_dirs:
      cloudlog.warning(f"snapd route copy found no segments for {route}")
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
          cloudlog.exception(f"snapd route segment copy failure for {seg}")

    threading.Thread(target=worker, daemon=True).start()
    return str(dest_root)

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

  def _update_accel_from_carstate(self, cs: log.CarState) -> None:
    try:
      a_ego = float(cs.aEgo)
    except Exception:
      a_ego = 0.0
    self.latest_accel_mps2 = a_ego
    self.latest_accel_g = a_ego / ACCEL_G

  def _openpilot_status_string(self) -> str:
    sdstate = self.last_sdstate
    if not sdstate:
      return "OP: unknown"
    state = sdstate.state
    names = log.SelfdriveState.OpenpilotState.names
    label = names.get(state, "unknown")
    return f"OP: {label}"

  def _override_string(self) -> str:
    cs = self.last_carstate
    steer = bool(cs and cs.steeringPressed)
    gas = bool(cs and cs.gasPressed)
    brake = bool(cs and cs.brakePressed)
    return f"Ovrd S:{'Y' if steer else 'N'} G:{'Y' if gas else 'N'} B:{'Y' if brake else 'N'}"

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

  def _copy_segments_enabled(self) -> bool:
    try:
      return self.params.get_bool("SnapdCopySegments")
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
      self.params.put("LastSnapEvent", json.dumps(summary))
    except Exception:
      cloudlog.exception("snapd last event write failure")


def main() -> None:
  try:
    recorder = SnapRecorder()
    recorder.run()
  except KeyboardInterrupt:
    pass


if __name__ == "__main__":
  main()
      "segments_dir": segments_dir,
