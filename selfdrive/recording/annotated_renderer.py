#!/usr/bin/env python3
"""
Annotated UI renderer that composites telemetry onto the road camera stream
and publishes NV12 frames via VisionIPC so encoderd (RK3588 MPP) can produce
the hardware-encoded `uiEncodeData` stream consumed by crashd/snapd.

This keeps CPU usage low by delegating the actual encoding to encoderd's MPP
path while still reusing the overlay logic present in this daemon.
"""
from __future__ import annotations

import math
import time
from typing import Optional, Tuple

import cereal.messaging as messaging
import numpy as np
from msgq.visionipc import VisionIpcClient, VisionIpcServer, VisionStreamType
from openpilot.common.swaglog import cloudlog
from openpilot.common.realtime import configure_recorder_process
from openpilot.selfdrive.plated.rga import PlateRGAInterface

try:
  import cv2  # type: ignore
except ImportError:
  cv2 = None  # type: ignore

ACCEL_G = 9.80665
UI_STREAM = VisionStreamType.VISION_STREAM_MAP


class AnnotatedRenderer:
  def __init__(self) -> None:
    if cv2 is None:
      raise RuntimeError("OpenCV is required for annotated rendering.")

    self.sm = messaging.SubMaster(['carState', 'selfdriveState', 'accelerometer', 'eopPlateOverlay'])
    self.vipc = VisionIpcClient("camerad", VisionStreamType.VISION_STREAM_ROAD, True)
    self.publisher = VisionIpcServer("annotated_renderer")
    self.publisher_ready = False
    self.publish_width = 0
    self.publish_height = 0
    self.frame_id = 0
    self.plate_interface = PlateRGAInterface()
    self.latest_plate_bbox: Optional[Tuple[int, int, int, int]] = None
    self.latest_plate_conf = 0.0
    self.latest_plate_frame_size: Optional[Tuple[int, int]] = None
    self.latest_accel_g = 0.0
    self.last_sent_ts = time.monotonic()

  def run(self) -> None:
    if not self.vipc.connect(True):
      raise RuntimeError("annotated_renderer failed to connect to camerad VIPC")
    cloudlog.info("annotated_renderer connected to road stream (%dx%d)",
                  self.vipc.width or 0, self.vipc.height or 0)

    while True:
      self.sm.update(0)
      self._update_plate_state()
      self._update_accel_state()

      buf = self.vipc.recv(100)
      if buf is None:
        continue

      frame = self._nv12_to_bgr(buf)
      if frame is None:
        continue

      annotated = self._draw_overlay(frame.copy())
      self._ensure_publisher(annotated)
      nv12 = self._bgr_to_nv12(annotated)
      ts_sof = self.vipc.timestamp_sof or time.monotonic_ns()
      ts_eof = self.vipc.timestamp_eof or ts_sof
      self.publisher.send(UI_STREAM, nv12, self.frame_id, ts_sof, ts_eof)
      self.frame_id += 1

  def _update_plate_state(self) -> None:
    if not self.sm.updated['eopPlateOverlay']:
      return
    overlay = self.sm['eopPlateOverlay'].eopPlateOverlay
    detections = overlay.detections
    if len(detections) == 0:
      self.latest_plate_bbox = None
      self.latest_plate_conf = 0.0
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

  def _update_accel_state(self) -> None:
    if not self.sm.updated['accelerometer']:
      return
    evt = self.sm['accelerometer']
    if evt is None or not evt.valid:
      return
    vec = evt.accelerometer.acceleration.v
    if len(vec) < 3:
      return
    mag = math.sqrt(vec[0] ** 2 + vec[1] ** 2 + vec[2] ** 2)
    self.latest_accel_g = mag / ACCEL_G

  def _draw_overlay(self, frame: np.ndarray) -> np.ndarray:
    cs = self.sm['carState'].carState if self.sm.recv_frame['carState'] else None
    sd = self.sm['selfdriveState'].selfdriveState if self.sm.recv_frame['selfdriveState'] else None

    if self.latest_plate_bbox:
      try:
        frame[:] = self.plate_interface.create_zoom_overlay(frame, self.latest_plate_bbox)
      except Exception:
        cloudlog.exception("annotated_renderer plate overlay failure")

    panel_h = min(200, frame.shape[0] // 4)
    panel_y = frame.shape[0] - panel_h
    panel = frame[panel_y:, :]
    overlay = panel.copy()
    cv2.rectangle(overlay, (0, 0), (overlay.shape[1], overlay.shape[0]), (0, 0, 0), -1)
    frame[panel_y:, :] = cv2.addWeighted(overlay, 0.65, panel, 0.35, 0)

    speed = cs.vEgo if cs else 0.0
    steer_torque = cs.steeringTorque if cs else 0.0
    lines = [
      f"Speed: {speed * 3.6:.1f} km/h | Accel: {self.latest_accel_g:.2f} g",
      f"OP Enabled: {bool(sd and sd.enabled)} | Active: {bool(sd and sd.active)}",
      f"Driver Overrides — Steer:{bool(cs and cs.steeringPressed)} Gas:{bool(cs and cs.gasPressed)} Brake:{bool(cs and cs.brakePressed)}",
      f"Pedals — Gas:{(cs.gas or 0.0):.2f} Brake:{(cs.brake or 0.0):.2f} Torque:{steer_torque:.1f} Nm",
      f"Plate Conf: {self.latest_plate_conf:.2f}" if self.latest_plate_bbox else "Plate: unavailable",
    ]
    y = panel_y + 40
    for line in lines:
      cv2.putText(frame, line, (40, y), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2, cv2.LINE_AA)
      y += 36
    return frame
  def _nv12_to_bgr(self, buf) -> Optional[np.ndarray]:
    if cv2 is None:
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
      cloudlog.exception("annotated_renderer NV12 conversion failure")
      return None

  def _ensure_publisher(self, frame: np.ndarray) -> None:
    if self.publisher_ready:
      return
    self.publish_height, self.publish_width = frame.shape[:2]
    frame_size = self.publish_width * self.publish_height * 3 // 2
    uv_offset = self.publish_width * self.publish_height
    self.publisher.create_buffers_with_sizes(
      UI_STREAM, 6, self.publish_width, self.publish_height, frame_size, self.publish_width, uv_offset)
    self.publisher.start_listener()
    self.publisher_ready = True

  def _bgr_to_nv12(self, frame: np.ndarray) -> np.ndarray:
    if cv2 is None:
      raise RuntimeError("OpenCV unavailable for NV12 conversion")
    h, w = frame.shape[:2]
    yuv = cv2.cvtColor(frame, cv2.COLOR_BGR2YUV_I420)
    flat = yuv.flatten()
    y_size = h * w
    uv_plane_size = y_size // 4
    y = flat[:y_size]
    u = flat[y_size:y_size + uv_plane_size]
    v = flat[y_size + uv_plane_size:y_size + 2 * uv_plane_size]
    uv = np.empty(uv_plane_size * 2, dtype=np.uint8)
    uv[0::2] = u
    uv[1::2] = v
    return np.concatenate((y, uv))


def main() -> None:
  try:
    configure_recorder_process(priority=1)
    renderer = AnnotatedRenderer()
    renderer.run()
  except KeyboardInterrupt:
    pass
  except Exception:
    cloudlog.exception("annotated_renderer crashed")


if __name__ == "__main__":
  main()
