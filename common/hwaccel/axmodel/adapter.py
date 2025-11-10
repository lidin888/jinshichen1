#!/usr/bin/env python3
"""AXCL/AXMODEL inference adapter (bridges HW backend to inference manager)."""

from __future__ import annotations

import logging
from typing import Any, List, Tuple

import cv2
import numpy as np

from openpilot.common.hwaccel.axmodel.backend import AXModelBackend
from openpilot.common.hwaccel.base import AccelerationTask, SessionHandle

from openpilot.common.inference.types import Backend, Detection, InferenceResult, ModelSpec
from openpilot.common.inference.adapters.base import InferenceAdapter

logger = logging.getLogger(__name__)


class AXModelAdapter(InferenceAdapter):
  """Adapter for AX-M1 accelerators (pyaxengine .axmodel)."""

  def __init__(self, spec: ModelSpec) -> None:
    super().__init__(spec)
    self._backend = AXModelBackend()
    self._handle: SessionHandle | None = None
    self._task = AccelerationTask(name=f"axmodel:{spec.model_id}", priority=spec.priority)

    metadata = spec.metadata
    self._model_format = metadata.get("yolo_format", "yolov8")
    self._input_size = spec.input_size
    self._obj_threshold = float(metadata.get("obj_threshold", 0.25))
    self._nms_threshold = float(metadata.get("nms_threshold", 0.45))
    self._class_names = metadata.get("classes")

    try:
      self._handle = self._backend.open(str(spec.model_path))
      logger.info("AXModelAdapter loaded %s", spec.model_id)
    except Exception as e:
      logger.error("Failed to initialize AXModelAdapter (%s): %s", spec.model_id, e)
      raise

  def close(self) -> None:
    if self._handle is not None:
      try:
        self._backend.close(self._handle)
      except Exception:
        pass
      self._handle = None

  def __del__(self):
    self.close()

  def infer(self, frame: np.ndarray, **_: Any) -> InferenceResult:
    if self._handle is None:
      raise RuntimeError("AXModelAdapter not initialized")

    input_tensor, scale, pad = self._preprocess(frame)
    outputs = self._backend.process(self._handle, self._task, tensor=input_tensor)
    detections = self._postprocess(outputs, scale, pad, frame.shape[:2])

    return InferenceResult(
      model_id=self.spec.model_id,
      backend_used=Backend.AXCL,
      detections=detections,
      processing_time_ms=0.0,
      raw_output=outputs,
      metadata={"source": "axmodel"},
    )

  def _preprocess(self, frame_bgr: np.ndarray) -> Tuple[np.ndarray, float, Tuple[int, int]]:
    h_src, w_src = frame_bgr.shape[:2]
    input_w, input_h = self._input_size
    scale = min(input_w / w_src, input_h / h_src)
    new_w, new_h = int(w_src * scale), int(h_src * scale)
    resized = cv2.resize(frame_bgr, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
    pad_w = max(0, (input_w - new_w) // 2)
    pad_h = max(0, (input_h - new_h) // 2)
    canvas = np.full((input_h, input_w, 3), 114, dtype=np.uint8)
    canvas[pad_h:pad_h + new_h, pad_w:pad_w + new_w] = resized
    rgb = cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB)
    tensor = rgb.astype(np.float32) / 255.0
    tensor = np.transpose(tensor, (2, 0, 1))[np.newaxis, ...]
    return tensor, scale, (pad_w, pad_h)

  def _postprocess(self, outputs: Any, scale: float, pad: Tuple[int, int], original_shape: Tuple[int, int]) -> List[Detection]:
    if not outputs:
      return []
    try:
      preds = outputs[0]
      preds = np.squeeze(preds)
    except Exception:
      return []
    if preds.ndim == 2:
      preds = preds.T

    boxes = preds[:4, :].T
    scores = preds[4, :]
    cls_probs = preds[5:, :].T

    cls_ids = np.argmax(cls_probs, axis=1)
    confidences = scores * np.max(cls_probs, axis=1)
    mask = confidences > self._obj_threshold
    boxes = boxes[mask]
    confidences = confidences[mask]
    cls_ids = cls_ids[mask]
    if boxes.shape[0] == 0:
      return []

    x1 = boxes[:, 0] - boxes[:, 2] / 2
    y1 = boxes[:, 1] - boxes[:, 3] / 2
    x2 = boxes[:, 0] + boxes[:, 2] / 2
    y2 = boxes[:, 1] + boxes[:, 3] / 2

    indices = cv2.dnn.NMSBoxes(
      boxes.tolist(),
      confidences.tolist(),
      self._obj_threshold,
      self._nms_threshold,
    )
    if len(indices) == 0:
      return []

    detections: List[Detection] = []
    pad_w, pad_h = pad
    h_orig, w_orig = original_shape
    for idx in indices:
      idx = int(idx) if isinstance(idx, (list, np.ndarray)) else int(idx)
      x1_i = (x1[idx] - pad_w) / scale
      y1_i = (y1[idx] - pad_h) / scale
      x2_i = (x2[idx] - pad_w) / scale
      y2_i = (y2[idx] - pad_h) / scale
      bbox = [
        int(max(0, min(w_orig - 1, x1_i))),
        int(max(0, min(h_orig - 1, y1_i))),
        int(max(0, min(w_orig - 1, x2_i))),
        int(max(0, min(h_orig - 1, y2_i))),
      ]
      class_id = int(cls_ids[idx])
      class_name = str(class_id) if not self._class_names else self._class_names[class_id]
      detections.append(Detection(
        class_id=class_id,
        class_name=class_name,
        confidence=float(confidences[idx]),
        bbox=(bbox[0], bbox[1], bbox[2], bbox[3]),
      ))
    return detections
