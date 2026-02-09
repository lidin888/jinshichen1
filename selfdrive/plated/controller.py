#!/usr/bin/env python3
"""EnhancedOpenPilot plated controller.

This module runs on RK3588-based comma devices and performs license plate
tracking on the same camera feed that drives the onroad UI. Detection runs on
an AXCL model (via InferenceClient) when available, falls back to a light-weight CPU heuristic, and
uses the shared RGA tooling for hardware crop/resize so overlays stay real-time.

When the `EPPlateEnabled` param is true the daemon publishes an
`eopPlateOverlay` message that the UI can consume to replace the standard road
stream with a composited overlay of each detected plate.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import List, Optional, Tuple

import cv2
import numpy as np

from cereal.visionipc import VisionStreamType
from openpilot.common.params import Params
from openpilot.common.inference import get_inference_client, InferenceClient
from openpilot.selfdrive.plated.rga import PlateRGAInterface


def _now() -> float:
  return time.monotonic()


@dataclass
class LicensePlateDetection:
  bbox: Tuple[int, int, int, int]
  confidence: float
  timestamp: float
  camera_id: str
  frame_width: int
  frame_height: int

  @property
  def normalized_bbox(self) -> Tuple[float, float, float, float]:
    w = max(1, self.frame_width)
    h = max(1, self.frame_height)
    x1, y1, x2, y2 = self.bbox
    return (x1 / w, y1 / h, x2 / w, y2 / h)

  @property
  def area(self) -> int:
    x1, y1, x2, y2 = self.bbox
    return max(0, x2 - x1) * max(0, y2 - y1)


@dataclass
class PlateOverlayPayload:
  camera_id: str
  frame_width: int
  frame_height: int
  timestamp_sof: int
  detections: List[LicensePlateDetection]


class PlateController:
  """Core controller handling inference and overlay prep."""

  def __init__(self) -> None:
    self.params = Params()
    self.enabled = self.params.get_bool("EOPPlateEnabled")
    self.show_zoom_overlay = self.params.get_bool("EOPPlateShowZoom")
    self.confidence_threshold = self._get_param_float("EOPPlateConfidenceThreshold", 0.5)
    self.zoom_factor = self._get_param_float("EOPPlateZoomFactor", 2.0)
    self.max_detections_per_frame = 5
    self.processing_fps = 20
    self.camera_configs = {
      "road": {
        "stream_type": VisionStreamType.VISION_STREAM_ROAD,
        "width": 1928,
        "height": 1208,
        "enabled": True,
      },
      "wide_road": {
        "stream_type": VisionStreamType.VISION_STREAM_WIDE_ROAD,
        "width": 1928,
        "height": 1208,
        "enabled": self.params.get_bool("EOPPlateUseWideCamera"),
      },
    }
    self.current_camera = "road"
    self.performance_stats = {
      "frames_processed": 0,
      "plates_detected": 0,
      "avg_detection_time": 0.0,
      "rknn_available": False,
      "rga_available": False,
    }
    self.frame_count = 0

    # Initialize RGA
    self._rga = PlateRGAInterface()
    self.performance_stats["rga_available"] = self._rga.hw_available

    # Initialize Inference Client (AXCL/RKNN via registry)
    self._client: Optional[InferenceClient] = None
    try:
      self._client = get_inference_client("license_plate")
      self.performance_stats["rknn_available"] = True  # Reusing key for general inference availability
    except Exception:
      self._client = None

    # Get input size from client if available, otherwise default
    self.input_size = (416, 416)  # Default for YOLOv4
    if self._client:
      # Assuming client exposes input size, or we hardcode based on registry
      pass

  def _get_param_float(self, name: str, default: float) -> float:
    try:
      raw = self.params.get(name)
      return float(raw) if raw else default
    except Exception:
      return default

  def refresh_runtime_params(self) -> None:
    self.enabled = self.params.get_bool("EOPPlateEnabled")
    self.show_zoom_overlay = self.params.get_bool("EOPPlateShowZoom")
    self.confidence_threshold = self._get_param_float("EOPPlateConfidenceThreshold", self.confidence_threshold)
    self.zoom_factor = self._get_param_float("EOPPlateZoomFactor", self.zoom_factor)
    self.camera_configs["wide_road"]["enabled"] = self.params.get_bool("EOPPlateUseWideCamera")

  def preprocess_frame(self, frame: np.ndarray) -> np.ndarray:
    # Use RGA for resize if available
    resized = self._rga.resize_frame(frame, self.input_size)

    # Model specific preprocessing (YOLOv4 usually expects RGB 0-1 or 0-255)
    # Adjust based on model requirements. Assuming standard normalization here.
    rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
    normalized = rgb.astype(np.float32) / 255.0
    return np.expand_dims(normalized, axis=0)

  def detect_plates(self, frame: np.ndarray, camera_id: str) -> List[LicensePlateDetection]:
    if not self.enabled:
      return []
    if self._client is not None:
      return self._detect_plates_inference(frame, camera_id)
    return self._detect_plates_cpu(frame, camera_id)

  def _detect_plates_inference(self, frame: np.ndarray, camera_id: str) -> List[LicensePlateDetection]:
    detections: List[LicensePlateDetection] = []
    try:
      start = _now()
      processed = self.preprocess_frame(frame)

      # Run inference
      outputs = self._client.run(processed)

      # Post-process
      detections = self._postprocess_outputs(outputs[0], frame.shape, camera_id)

      elapsed = (_now() - start) * 1000
      self._update_stats(len(detections), elapsed)
    except Exception:
      # Fallback to CPU on error
      detections = self._detect_plates_cpu(frame, camera_id)
    return detections

  def _detect_plates_cpu(self, frame: np.ndarray, camera_id: str) -> List[LicensePlateDetection]:
    start = _now()
    detections: List[LicensePlateDetection] = []
    try:
      gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
      edges = cv2.Canny(gray, 50, 150)
      contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
      for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if h == 0:
          continue
        aspect = w / h
        area = w * h
        if 2.0 <= aspect <= 6.5 and area > 1200:
          confidence = min(0.95, area / 15000)
          if confidence >= self.confidence_threshold:
            detections.append(
              LicensePlateDetection(
                bbox=(x, y, x + w, y + h),
                confidence=confidence,
                timestamp=_now(),
                camera_id=camera_id,
                frame_width=frame.shape[1],
                frame_height=frame.shape[0],
              )
            )
      detections = self._apply_nms(detections)
      detections = sorted(detections, key=lambda d: d.confidence, reverse=True)[: self.max_detections_per_frame]
    finally:
      elapsed = (_now() - start) * 1000
      self._update_stats(len(detections), elapsed)
    return detections

  def _postprocess_outputs(self, outputs: np.ndarray, frame_shape: Tuple[int, int, int], camera_id: str) -> List[LicensePlateDetection]:
    # Assuming YOLOv4 output format: [x, y, w, h, conf, cls]
    # Adjust if model output format differs
    detections: List[LicensePlateDetection] = []
    height, width = frame_shape[:2]
    try:
      candidates = outputs[0] if outputs.ndim == 3 else outputs
    except Exception:
      candidates = outputs

    for detection in candidates:
      if detection.shape[0] < 6:
        continue
      x, y, w, h, conf, _cls = detection[:6]
      if conf < self.confidence_threshold:
        continue
      x1 = int((x - w / 2) * width)
      y1 = int((y - h / 2) * height)
      x2 = int((x + w / 2) * width)
      y2 = int((y + h / 2) * height)
      x1 = max(0, min(x1, width - 1))
      y1 = max(0, min(y1, height - 1))
      x2 = max(x1 + 1, min(x2, width))
      y2 = max(y1 + 1, min(y2, height))
      detections.append(
        LicensePlateDetection(
          bbox=(x1, y1, x2, y2),
          confidence=float(conf),
          timestamp=_now(),
          camera_id=camera_id,
          frame_width=width,
          frame_height=height,
        )
      )
    detections = self._apply_nms(detections)
    return detections[: self.max_detections_per_frame]

  def _apply_nms(self, detections: List[LicensePlateDetection]) -> List[LicensePlateDetection]:
    if len(detections) <= 1:
      return detections
    detections = sorted(detections, key=lambda d: d.confidence, reverse=True)
    keep: List[LicensePlateDetection] = []
    while detections:
      best = detections.pop(0)
      keep.append(best)
      remaining: List[LicensePlateDetection] = []
      for det in detections:
        if self._iou(best.bbox, det.bbox) < 0.45:
          remaining.append(det)
      detections = remaining
    return keep

  @staticmethod
  def _iou(a: Tuple[int, int, int, int], b: Tuple[int, int, int, int]) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1 = max(ax1, bx1)
    iy1 = max(ay1, by1)
    ix2 = min(ax2, bx2)
    iy2 = min(ay2, by2)
    if ix2 <= ix1 or iy2 <= iy1:
      return 0.0
    inter = (ix2 - ix1) * (iy2 - iy1)
    union = (ax2 - ax1) * (ay2 - ay1) + (bx2 - bx1) * (by2 - by1) - inter
    return inter / union if union else 0.0

  def _update_stats(self, detections: int, detection_time_ms: float) -> None:
    stats = self.performance_stats
    stats["frames_processed"] += 1
    stats["plates_detected"] += detections
    frames = max(1, stats["frames_processed"])
    stats["avg_detection_time"] = ((frames - 1) * stats["avg_detection_time"] + detection_time_ms) / frames

  def build_overlay_payload(
    self, camera_id: str, frame_shape: Tuple[int, int, int], timestamp_sof: int, detections: List[LicensePlateDetection]
  ) -> Optional[PlateOverlayPayload]:
    if not detections:
      return None
    return PlateOverlayPayload(
      camera_id=camera_id,
      frame_width=frame_shape[1],
      frame_height=frame_shape[0],
      timestamp_sof=timestamp_sof,
      detections=detections,
    )
