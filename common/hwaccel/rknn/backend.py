#!/usr/bin/env python3
"""RKNN backend wrapper building on the inference manager."""

from __future__ import annotations

import time
from typing import Any, List, Tuple

import numpy as np

from selfdrive.modeld.vision.yolo_rknn import YoloRKNNDetector

from ..base import AccelerationTask, HardwareBackend, SessionHandle
from ...inference.types import Backend as InferenceBackend
from ...inference.types import Detection, InferenceResult, ModelSpec, TaskType


class RKNNBackend(HardwareBackend):
  backend_name = "rknn"

  def __init__(self) -> None:
    self._detectors: dict[str, YoloRKNNDetector] = {}

  def open(self,
           model_path: str,
           model_format: str = "yolov8",
           input_size: Tuple[int, int] = (640, 640),
           obj_threshold: float = 0.25,
           nms_threshold: float = 0.45,
           classes: List[str] | None = None,
           use_npu_cores: str = "all",
           **_: Any) -> SessionHandle:
    detector = YoloRKNNDetector(
      model_path,
      model_format=model_format,
      input_size=input_size,
      obj_threshold=obj_threshold,
      nms_threshold=nms_threshold,
      classes=classes,
      use_npu_cores=use_npu_cores,
    )
    self._detectors[model_path] = detector
    return SessionHandle(name="rknn", metadata={"model_path": model_path})

  def close(self, handle: SessionHandle) -> None:
    model_path = handle.metadata.get("model_path")
    if model_path in self._detectors:
      detector = self._detectors.pop(model_path)
      detector.close()
    handle.metadata["closed"] = True

  def process(self,
              handle: SessionHandle,
              task: AccelerationTask,
              *,
              frame: np.ndarray,
              spec: ModelSpec | None = None,
              **kwargs: Any) -> InferenceResult:
    model_path = handle.metadata.get("model_path")
    detector = self._detectors.get(model_path)
    if detector is None:
      raise RuntimeError(f"RKNN model not opened: {model_path}")

    start = time.perf_counter()
    raw_detections = detector.infer(frame)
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

    model_id = spec.model_id if spec else task.name
    return InferenceResult(
      model_id=model_id,
      backend_used=InferenceBackend.RKNN,
      detections=detections,
      processing_time_ms=elapsed_ms,
      raw_output=raw_detections,
      metadata={"source": "rknn"},
    )
