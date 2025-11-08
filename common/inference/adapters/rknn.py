#!/usr/bin/env python3
"""RKNN-based inference adapter."""

from __future__ import annotations

import time
from typing import Any, List

import numpy as np

from ..types import Backend, Detection, InferenceResult, ModelSpec
from .base import InferenceAdapter


class RKNNYoloAdapter(InferenceAdapter):
  """Adapter for YOLO-style RKNN detectors."""

  def __init__(self, spec: ModelSpec) -> None:
    super().__init__(spec)
    from selfdrive.modeld.vision.yolo_rknn import YoloRKNNDetector

    metadata = spec.metadata
    model_format = metadata.get("yolo_format", "yolov8")
    obj_threshold = float(metadata.get("obj_threshold", 0.25))
    nms_threshold = float(metadata.get("nms_threshold", 0.45))
    classes = metadata.get("classes")
    self._detector = YoloRKNNDetector(
      str(spec.model_path),
      model_format=model_format,
      input_size=spec.input_size,
      obj_threshold=obj_threshold,
      nms_threshold=nms_threshold,
      classes=classes,
      use_npu_cores=spec.cores or "all",
    )

  def infer(self, frame: np.ndarray, **_: Any) -> InferenceResult:
    start = time.perf_counter()
    raw_detections = self._detector.infer(frame)
    elapsed_ms = (time.perf_counter() - start) * 1000.0

    detections: List[Detection] = []
    for det in raw_detections:
      x1, y1, x2, y2 = det.bbox
      detections.append(Detection(
        class_id=int(det.cls_id),
        class_name=det.label,
        confidence=float(det.score),
        bbox=(int(x1), int(y1), int(x2), int(y2)),
        mask=det.mask,
      ))

    return InferenceResult(
      model_id=self.spec.model_id,
      backend_used=Backend.RKNN,
      detections=detections,
      processing_time_ms=elapsed_ms,
      raw_output=raw_detections,
      metadata={"source": "rknn"},
    )
