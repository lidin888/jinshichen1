#!/usr/bin/env python3
"""Plated daemon tying controllers to messaging + RGA overlays."""

from __future__ import annotations

import argparse
from typing import Dict, Optional, Tuple

import cv2
import numpy as np

import cereal.messaging as messaging
from cereal.visionipc import VisionIpcClient
from openpilot.common.realtime import Ratekeeper
from openpilot.selfdrive.plated.controller import (
  PlateController,
  PlateOverlayPayload,
  LicensePlateDetection,
)


class PlateDaemon:
  """Daemon wiring camera feeds to the plate controller."""

  def __init__(self) -> None:
    self.controller = PlateController()
    self.rk = Ratekeeper(self.controller.processing_fps, print_delay_threshold=0.05)
    self.pm = messaging.PubMaster(["eopPlateOverlay", "eopPlateDebug"])
    self.sm = messaging.SubMaster(["deviceState", "selfdriveState", "carState"])
    self.camera_clients: Dict[str, VisionIpcClient] = {}
    self._connect_cameras()

  def _connect_cameras(self) -> None:
    for camera_id, cfg in self.controller.camera_configs.items():
      if not cfg.get("enabled", False):
        continue
      try:
        client = VisionIpcClient("camerad", cfg["stream_type"], True, None)
        if client.connect(False):
          self.camera_clients[camera_id] = client
      except Exception:
        continue

  def _read_frame(self, client: VisionIpcClient) -> Optional[Tuple[np.ndarray, int]]:
    buf = client.recv()
    if buf is None:
      return None
    try:
      frame = np.frombuffer(buf.data, dtype=np.uint8).reshape((buf.height, buf.width, 3))
    except Exception:
      return None
    return frame, buf.timestamp_sof

  def update_camera_state(self) -> None:
    self.sm.update(0)
    if self.sm.updated["carState"]:
      cs = self.sm["carState"].getCarState()
      if cs.getLeftBlinker():
        desired = "wide_road" if self.controller.camera_configs.get("wide_road", {}).get("enabled") else "road"
        self.controller.current_camera = desired
      elif cs.getRightBlinker():
        desired = "wide_road" if self.controller.camera_configs.get("wide_road", {}).get("enabled") else "road"
        self.controller.current_camera = desired
      else:
        self.controller.current_camera = "wide_road" if self.controller.camera_configs.get("wide_road", {}).get("enabled") else "road"

  def publish_overlay(self, payload: PlateOverlayPayload) -> None:
    msg = messaging.new_message("eopPlateOverlay")
    overlay = msg.eopPlateOverlay
    overlay.cameraId = payload.camera_id
    overlay.frameWidth = int(payload.frame_width)
    overlay.frameHeight = int(payload.frame_height)
    overlay.timestampSof = int(payload.timestamp_sof)
    overlay.zoomEnabled = self.controller.show_zoom_overlay
    overlay.zoomFactor = float(self.controller.zoom_factor)
    detections_list = overlay.init("detections", len(payload.detections))
    for idx, det in enumerate(payload.detections):
      det_msg = detections_list[idx]
      det_msg.cameraId = det.camera_id
      det_msg.confidence = det.confidence
      det_msg.bboxX1, det_msg.bboxY1, det_msg.bboxX2, det_msg.bboxY2 = det.normalized_bbox
      det_msg.area = float(det.area)
    self.pm.send("eopPlateOverlay", msg)

  def publish_debug(self, detections: int) -> None:
    stats = self.controller.performance_stats
    msg = messaging.new_message("eopPlateDebug")
    debug = msg.eopPlateDebug
    debug.enabled = self.controller.enabled
    debug.detectionCount = detections
    debug.framesProcessed = stats["frames_processed"]
    debug.platesDetected = stats["plates_detected"]
    debug.avgDetectionTime = stats["avg_detection_time"]
    debug.rknnAvailable = bool(stats["rknn_available"])
    debug.rgaAvailable = bool(stats["rga_available"])
    self.pm.send("eopPlateDebug", msg)

  def run(self) -> None:
    while True:
      self.rk.keep_time()
      self.controller.refresh_runtime_params()
      self.update_camera_state()

      if not self.controller.enabled:
        self.publish_debug(0)
        continue

      camera_id = self.controller.current_camera
      client = self.camera_clients.get(camera_id)
      if client is None:
        self.publish_debug(0)
        continue

      frame_and_ts = self._read_frame(client)
      if frame_and_ts is None:
        self.publish_debug(0)
        continue
      frame, timestamp = frame_and_ts
      detections = self.controller.detect_plates(frame, camera_id)
      payload = self.controller.build_overlay_payload(camera_id, frame.shape, timestamp, detections)
      if payload is not None:
        self.publish_overlay(payload)
      self.publish_debug(len(detections))


def _run_detection_test() -> None:
  controller = PlateController()
  test_frame = np.zeros((720, 1280, 3), dtype=np.uint8)
  cv2.rectangle(test_frame, (400, 320), (900, 420), (255, 255, 255), -1)
  cv2.putText(test_frame, "EOP", (520, 380), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (0, 0, 0), 2)
  detections = controller.detect_plates(test_frame, "road")
  print(f"Detected {len(detections)} plates")
  for det in detections:
    print(det)


def main() -> None:
  parser = argparse.ArgumentParser(description="Plated controller daemon")
  parser.add_argument("--test", action="store_true", help="Run offline detection test")
  args = parser.parse_args()
  if args.test:
    _run_detection_test()
  else:
    daemon = PlateDaemon()
    daemon.run()


if __name__ == "__main__":
  main()
