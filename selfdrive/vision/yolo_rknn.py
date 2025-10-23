#!/usr/bin/env python3
"""
YOLO object detector using RKNNLite runtime on RK3588.

Supports YOLOv5 (anchor-based) and YOLOv8 (anchor-free) .rknn models converted via
the official Rockchip toolkit. Derived from the LubanCat RKNN reference examples.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Sequence, Tuple

import cv2
import numpy as np

try:
  from rknnlite.api import RKNNLite
  RKNN_AVAILABLE = True
except ImportError:
  RKNNLite = None
  RKNN_AVAILABLE = False


COCO_CLASSES = (
  "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat",
  "traffic light", "fire hydrant", "stop sign", "parking meter", "bench",
  "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe",
  "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard", "sports ball",
  "kite", "baseball bat", "baseball glove", "skateboard", "surfboard", "tennis racket", "bottle",
  "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange",
  "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch", "potted plant",
  "bed", "dining table", "toilet", "tv", "laptop", "mouse", "remote", "keyboard", "cell phone",
  "microwave", "oven", "toaster", "sink", "refrigerator", "book", "clock", "vase", "scissors",
  "teddy bear", "hair drier", "toothbrush",
)


@dataclass
class Detection:
  cls_id: int
  score: float
  bbox: Tuple[float, float, float, float]  # x1, y1, x2, y2 in source image coordinates

  @property
  def label(self) -> str:
    if 0 <= self.cls_id < len(COCO_CLASSES):
      return COCO_CLASSES[self.cls_id]
    return str(self.cls_id)


def _softmax(x: np.ndarray, axis: int = -1) -> np.ndarray:
  x_max = np.max(x, axis=axis, keepdims=True)
  exp_x = np.exp(x - x_max)
  return exp_x / np.sum(exp_x, axis=axis, keepdims=True)


class YoloRKNNDetector:
  def __init__(
      self,
      model_path: str | Path,
      model_format: str = "yolov5",
      input_size: Tuple[int, int] = (640, 640),
      obj_threshold: float = 0.25,
      nms_threshold: float = 0.45,
      classes: Sequence[str] | None = None,
      use_npu_cores: str = "all",
  ) -> None:
    if not RKNN_AVAILABLE:
      raise ImportError("RKNNLite not available - install rknn-toolkit-lite2 on the RK3588 device")

    self.model_path = Path(model_path)
    if not self.model_path.exists():
      raise FileNotFoundError(f"RKNN model not found: {self.model_path}")

    self.model_format = model_format.lower()
    if self.model_format not in {"yolov5", "yolov8"}:
      raise ValueError("model_format must be 'yolov5' or 'yolov8'")

    self.input_size = (int(input_size[0]), int(input_size[1]))
    self.obj_threshold = float(obj_threshold)
    self.nms_threshold = float(nms_threshold)
    self.classes = list(classes) if classes is not None else list(COCO_CLASSES)
    self.anchors = (
      ((10.0, 13.0), (16.0, 30.0), (33.0, 23.0)),
      ((30.0, 61.0), (62.0, 45.0), (59.0, 119.0)),
      ((116.0, 90.0), (156.0, 198.0), (373.0, 326.0)),
    )

    self.rknn = RKNNLite(verbose=False)
    ret = self.rknn.load_rknn(str(self.model_path))
    if ret != 0:
      raise RuntimeError(f"Failed to load RKNN model: {self.model_path}")

    core_mask = self._parse_core_mask(use_npu_cores)
    ret = self.rknn.init_runtime(core_mask=core_mask)
    if ret != 0:
      raise RuntimeError(f"Failed to initialize RKNN runtime ({self.model_path}, cores={use_npu_cores})")

    print(f"✅ YOLO RKNN model loaded: {self.model_path.name} ({self.model_format}, input={self.input_size})")

  @staticmethod
  def _parse_core_mask(use_npu_cores: str) -> int:
    if use_npu_cores == "all":
      return RKNNLite.NPU_CORE_ALL
    mask = 0
    for token in use_npu_cores.split(","):
      token = token.strip()
      if token == "0":
        mask |= RKNNLite.NPU_CORE_0
      elif token == "1":
        mask |= RKNNLite.NPU_CORE_1
      elif token == "2":
        mask |= RKNNLite.NPU_CORE_2
    return mask or RKNNLite.NPU_CORE_ALL

  def close(self) -> None:
    if self.rknn is not None:
      self.rknn.release()
      self.rknn = None

  def __del__(self) -> None:
    self.close()

  def infer(self, frame_bgr: np.ndarray) -> List[Detection]:
    """Run detection on a BGR frame."""
    if self.rknn is None:
      return []

    rgb, ratio, dwdh = self._letterbox(frame_bgr)
    outputs = self.rknn.inference(inputs=[rgb])

    if self.model_format == "yolov5":
      boxes, scores, classes = self._postprocess_v5(outputs)
    else:
      boxes, scores, classes = self._postprocess_v8(outputs)

    if boxes is None:
      return []

    boxes = self._scale_boxes(frame_bgr.shape[:2], boxes, ratio, dwdh)

    detections: List[Detection] = []
    for box, score, cls in zip(boxes, scores, classes):
      if cls < 0 or cls >= len(self.classes):
        continue
      x1, y1, x2, y2 = box
      detections.append(Detection(int(cls), float(score), (float(x1), float(y1), float(x2), float(y2))))
    return detections

  def _letterbox(self, frame_bgr: np.ndarray, color: Tuple[int, int, int] = (0, 0, 0)) -> Tuple[np.ndarray, float, Tuple[float, float]]:
    h, w = frame_bgr.shape[:2]
    target_w, target_h = self.input_size

    scale = min(target_w / w, target_h / h)
    new_w, new_h = int(round(w * scale)), int(round(h * scale))
    resized = cv2.resize(frame_bgr, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
    canvas = np.full((target_h, target_w, 3), color, dtype=np.uint8)
    dw = (target_w - new_w) / 2
    dh = (target_h - new_h) / 2
    left, top = int(round(dw - 0.1)), int(round(dh - 0.1))
    canvas[top:top + new_h, left:left + new_w, :] = resized
    rgb = cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB)
    return rgb, scale, (dw, dh)

  def _scale_boxes(self, src_shape: Tuple[int, int], boxes: np.ndarray, ratio: float, dwdh: Tuple[float, float]) -> np.ndarray:
    """Map boxes from letterboxed image back to original frame size."""
    h, w = src_shape
    dw, dh = dwdh

    if boxes.size == 0:
      return boxes

    boxes = boxes.copy()
    boxes[:, [0, 2]] -= dw
    boxes[:, [1, 3]] -= dh
    boxes[:, :4] /= ratio

    boxes[:, 0] = np.clip(boxes[:, 0], 0, w - 1)
    boxes[:, 2] = np.clip(boxes[:, 2], 0, w - 1)
    boxes[:, 1] = np.clip(boxes[:, 1], 0, h - 1)
    boxes[:, 3] = np.clip(boxes[:, 3], 0, h - 1)
    return boxes

  def _postprocess_v5(self, outputs: Iterable[np.ndarray]) -> Tuple[np.ndarray | None, np.ndarray | None, np.ndarray | None]:
    processed = []
    confidences = []
    class_scores = []

    for output, anchors in zip(outputs, self.anchors):
      num_anchors = len(anchors)
      reshaped = output.reshape(num_anchors, -1, *output.shape[-2:])

      box = self._decode_yolov5_boxes(reshaped[:, :4, :, :], anchors)
      processed.append(box)
      confidences.append(self._flatten(reshaped[:, 4:5, :, :]))
      class_scores.append(self._flatten(reshaped[:, 5:, :, :]))

    boxes = np.concatenate([self._flatten(p) for p in processed], axis=0)
    box_conf = np.concatenate(confidences, axis=0).reshape(-1)
    class_probs = np.concatenate(class_scores, axis=0)

    class_max = np.max(class_probs, axis=-1)
    class_ids = np.argmax(class_probs, axis=-1)
    keep = class_max * box_conf >= self.obj_threshold
    if not np.any(keep):
      return None, None, None

    boxes = boxes[keep]
    class_ids = class_ids[keep]
    scores = (class_max * box_conf)[keep]

    keep = self._nms(boxes, scores)
    if keep.size == 0:
      return None, None, None

    return boxes[keep], scores[keep], class_ids[keep]

  def _decode_yolov5_boxes(self, position: np.ndarray, anchors: Sequence[Tuple[float, float]]) -> np.ndarray:
    grid_h, grid_w = position.shape[2:4]
    col, row = np.meshgrid(np.arange(grid_w), np.arange(grid_h))
    col = col.reshape(1, 1, grid_h, grid_w)
    row = row.reshape(1, 1, grid_h, grid_w)
    stride = np.array([self.input_size[0] // grid_w, self.input_size[1] // grid_h]).reshape(1, 2, 1, 1)

    anchors = np.array(anchors).reshape(len(anchors), 1, 1, 2)
    box_xy = position[:, :2, :, :] * 2 - 0.5
    box_wh = np.square(position[:, 2:4, :, :] * 2) * anchors.transpose(0, 3, 1, 2)

    box_xy += np.concatenate((col, row), axis=1)
    box_xy *= stride

    xyxy = np.concatenate((box_xy, box_wh), axis=1)
    boxes = np.zeros_like(xyxy)
    boxes[:, 0, :, :] = xyxy[:, 0, :, :] - xyxy[:, 2, :, :] / 2
    boxes[:, 1, :, :] = xyxy[:, 1, :, :] - xyxy[:, 3, :, :] / 2
    boxes[:, 2, :, :] = xyxy[:, 0, :, :] + xyxy[:, 2, :, :] / 2
    boxes[:, 3, :, :] = xyxy[:, 1, :, :] + xyxy[:, 3, :, :] / 2
    return boxes

  def _postprocess_v8(self, outputs: Sequence[np.ndarray]) -> Tuple[np.ndarray | None, np.ndarray | None, np.ndarray | None]:
    num_branches = 3
    pair_per_branch = len(outputs) // num_branches
    boxes, class_probs, obj_conf = [], [], []

    for i in range(num_branches):
      box_dist = outputs[pair_per_branch * i]
      cls_prob = outputs[pair_per_branch * i + 1]

      decoded_boxes = self._box_process_v8(box_dist)
      boxes.append(decoded_boxes)
      class_probs.append(self._flatten(cls_prob))
      obj_conf.append(np.ones_like(class_probs[-1][:, :1], dtype=np.float32))

    boxes = np.concatenate([self._flatten(b) for b in boxes], axis=0)
    class_probs = np.concatenate(class_probs, axis=0)
    obj_conf = np.concatenate(obj_conf, axis=0).reshape(-1)

    class_max = np.max(class_probs, axis=-1)
    class_ids = np.argmax(class_probs, axis=-1)
    keep = class_max * obj_conf >= self.obj_threshold
    if not np.any(keep):
      return None, None, None

    boxes = boxes[keep]
    class_ids = class_ids[keep]
    scores = (class_max * obj_conf)[keep]

    keep = self._nms(boxes, scores)
    if keep.size == 0:
      return None, None, None

    return boxes[keep], scores[keep], class_ids[keep]

  def _box_process_v8(self, position: np.ndarray) -> np.ndarray:
    grid_h, grid_w = position.shape[2:4]
    col, row = np.meshgrid(np.arange(grid_w), np.arange(grid_h))
    col = col.reshape(1, 1, grid_h, grid_w)
    row = row.reshape(1, 1, grid_h, grid_w)
    stride = np.array([self.input_size[0] // grid_w, self.input_size[1] // grid_h]).reshape(1, 2, 1, 1)

    position = self._dfl(position)
    xy1 = (np.concatenate((col, row), axis=1) + 0.5 - position[:, :2, :, :]) * stride
    xy2 = (np.concatenate((col, row), axis=1) + 0.5 + position[:, 2:4, :, :]) * stride
    return np.concatenate((xy1, xy2), axis=1)

  def _dfl(self, position: np.ndarray) -> np.ndarray:
    n, c, h, w = position.shape
    p_num = 4
    mc = c // p_num
    x = position.reshape(n, p_num, mc, h, w)
    probs = _softmax(x, axis=2)
    acc = np.arange(mc, dtype=np.float32).reshape(1, 1, mc, 1, 1)
    return np.sum(probs * acc, axis=2)

  def _flatten(self, array: np.ndarray) -> np.ndarray:
    channels = array.shape[1]
    array = array.transpose(0, 2, 3, 1)
    return array.reshape(-1, channels)

  def _nms(self, boxes: np.ndarray, scores: np.ndarray) -> np.ndarray:
    x1 = boxes[:, 0]
    y1 = boxes[:, 1]
    x2 = boxes[:, 2]
    y2 = boxes[:, 3]

    areas = (x2 - x1) * (y2 - y1)
    order = scores.argsort()[::-1]
    keep: List[int] = []

    while order.size > 0:
      i = order[0]
      keep.append(i)

      xx1 = np.maximum(x1[i], x1[order[1:]])
      yy1 = np.maximum(y1[i], y1[order[1:]])
      xx2 = np.minimum(x2[i], x2[order[1:]])
      yy2 = np.minimum(y2[i], y2[order[1:]])

      w = np.maximum(0.0, xx2 - xx1)
      h = np.maximum(0.0, yy2 - yy1)
      inter = w * h
      iou = inter / (areas[i] + areas[order[1:]] - inter + 1e-6)
      inds = np.where(iou <= self.nms_threshold)[0]
      order = order[inds + 1]

    return np.array(keep, dtype=np.int64)


def estimate_object_width(label: str) -> float:
  """Rudimentary width estimates (meters) for distance approximation."""
  label = label.lower()
  if label in {"car", "bus", "truck", "train"}:
    return 1.8 if label == "car" else 2.5
  if label in {"motorcycle", "motorbike", "bicycle"}:
    return 0.6
  if label == "person":
    return 0.5
  return 1.0
