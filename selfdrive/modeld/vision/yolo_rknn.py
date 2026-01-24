#!/usr/bin/env python3
"""
YOLO object detector using RKNNLite runtime on RK3588.

Supports YOLOv5 (anchor-based) and YOLOv8 (anchor-free) .rknn models converted via
the official Rockchip toolkit. Derived from the LubanCat RKNN reference examples.
"""

from __future__ import annotations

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

# from openpilot.common.hardware.rk3588.npu import parse_core_mask


COCO_CLASSES = (
  "person",
  "bicycle",
  "car",
  "motorcycle",
  "airplane",
  "bus",
  "train",
  "truck",
  "boat",
  "traffic light",
  "fire hydrant",
  "stop sign",
  "parking meter",
  "bench",
  "bird",
  "cat",
  "dog",
  "horse",
  "sheep",
  "cow",
  "elephant",
  "bear",
  "zebra",
  "giraffe",
  "backpack",
  "umbrella",
  "handbag",
  "tie",
  "suitcase",
  "frisbee",
  "skis",
  "snowboard",
  "sports ball",
  "kite",
  "baseball bat",
  "baseball glove",
  "skateboard",
  "surfboard",
  "tennis racket",
  "bottle",
  "wine glass",
  "cup",
  "fork",
  "knife",
  "spoon",
  "bowl",
  "banana",
  "apple",
  "sandwich",
  "orange",
  "broccoli",
  "carrot",
  "hot dog",
  "pizza",
  "donut",
  "cake",
  "chair",
  "couch",
  "potted plant",
  "bed",
  "dining table",
  "toilet",
  "tv",
  "laptop",
  "mouse",
  "remote",
  "keyboard",
  "cell phone",
  "microwave",
  "oven",
  "toaster",
  "sink",
  "refrigerator",
  "book",
  "clock",
  "vase",
  "scissors",
  "teddy bear",
  "hair drier",
  "toothbrush",
)


@dataclass
class Detection:
  cls_id: int
  score: float
  bbox: Tuple[float, float, float, float]  # x1, y1, x2, y2 in source image coordinates
  mask: np.ndarray | None = None  # Segmentation mask [H, W] boolean array, None if not available

  @property
  def label(self) -> str:
    if 0 <= self.cls_id < len(COCO_CLASSES):
      return COCO_CLASSES[self.cls_id]
    return str(self.cls_id)

  @property
  def has_mask(self) -> bool:
    return self.mask is not None and self.mask.size > 0


def _softmax(x: np.ndarray, axis: int = -1) -> np.ndarray:
  x_max = np.max(x, axis=axis, keepdims=True)
  exp_x = np.exp(x - x_max)
  return exp_x / np.sum(exp_x, axis=axis, keepdims=True)


def _sigmoid(x: np.ndarray) -> np.ndarray:
  return 1.0 / (1.0 + np.exp(-x))


from openpilot.selfdrive.modeld.vision.rga_wrapper import get_rga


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

    # Initialize RGA (singleton)
    self.rga = get_rga()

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

    # Map cores to RKNNLite constants (proven pattern)
    # Default to RKNNLite.NPU_CORE_0_1_2 (all cores) if 'all' or unknown
    # But for safety/proven pattern, let's use explicit mapping
    core_mask = RKNNLite.NPU_CORE_0_1_2
    if use_npu_cores == "0":
      core_mask = RKNNLite.NPU_CORE_0
    elif use_npu_cores == "1":
      core_mask = RKNNLite.NPU_CORE_1
    elif use_npu_cores == "2":
      core_mask = RKNNLite.NPU_CORE_2
    elif use_npu_cores == "0,1":
      core_mask = RKNNLite.NPU_CORE_0_1

    ret = self.rknn.init_runtime(core_mask=core_mask, async_mode=True)
    if ret != 0:
      raise RuntimeError(f"Failed to initialize RKNN runtime ({self.model_path})")

    print(f"✅ YOLO RKNN model loaded: {self.model_path.name} ({self.model_format}, input={self.input_size})")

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

    # Detect segmentation model: YOLOv8-seg has 13 outputs (12 detection + 1 proto)
    is_segmentation = len(outputs) == 13 and self.model_format == "yolov8"

    if self.model_format == "yolov5":
      boxes, scores, classes, masks = self._postprocess_v5(outputs, is_segmentation)
    else:
      boxes, scores, classes, masks = self._postprocess_v8(outputs, is_segmentation)

    if boxes is None:
      return []

    boxes = self._scale_boxes(frame_bgr.shape[:2], boxes, ratio, dwdh)

    # Scale masks to original frame size if present
    if masks is not None and is_segmentation:
      masks = self._scale_masks(frame_bgr.shape[:2], masks, boxes, ratio, dwdh)

    detections: List[Detection] = []
    for i, (box, score, cls) in enumerate(zip(boxes, scores, classes)):
      if cls < 0 or cls >= len(self.classes):
        continue
      x1, y1, x2, y2 = box
      mask = masks[i] if masks is not None else None
      detections.append(Detection(int(cls), float(score), (float(x1), float(y1), float(x2), float(y2)), mask))
    return detections

  def _letterbox(self, frame_bgr: np.ndarray, color: Tuple[int, int, int] = (0, 0, 0)) -> Tuple[np.ndarray, float, Tuple[float, float]]:
    # Create output buffer
    target_w, target_h = self.input_size
    canvas = np.full((target_h, target_w, 3), color, dtype=np.uint8)

    # Use RGA (or fallback)
    # RGA prefers BGR->BGR resize? or RGB. cv2 is BGR. RKNN usually expects RGB.
    # rga_wrapper converts BGR->RGB if we ask for RGB_888 dst output
    # let's modify rga_wrapper to handle format or just assume BGR input -> BGR output then cvTColor?
    # Actually rga_wrapper.py as written does simple resize.
    # Let's trust rga_wrapper fallback to behave like cv2 resize+pad.

    # NOTE: The previous code did RGB conversion at the end. RGA can do it in one pass.
    # Current rga_wrapper needs target format param?
    # The _cv2_letterbox fallback does NOT do Color conversion.
    # So we should do:
    # 1. Letterbox (BGR->BGR)
    # 2. cvtColor (BGR->RGB)
    # This keeps behavior consistent between RGA/CV2 paths for now without overcomplicating wrapper logic

    scale, (dw, dh) = self.rga.letterbox(frame_bgr, frame_bgr.shape[:2], canvas, (target_h, target_w), color)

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

  def _postprocess_v5(
    self, outputs: Iterable[np.ndarray], is_segmentation: bool = False
  ) -> Tuple[np.ndarray | None, np.ndarray | None, np.ndarray | None, np.ndarray | None]:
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
      return None, None, None, None

    boxes = boxes[keep]
    class_ids = class_ids[keep]
    scores = (class_max * box_conf)[keep]

    keep = self._nms(boxes, scores)
    if keep.size == 0:
      return None, None, None, None

    # YOLOv5 segmentation not yet implemented
    return boxes[keep], scores[keep], class_ids[keep], None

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

  def _postprocess_v8(
    self, outputs: Sequence[np.ndarray], is_segmentation: bool = False
  ) -> Tuple[np.ndarray | None, np.ndarray | None, np.ndarray | None, np.ndarray | None]:
    num_branches = 3
    pair_per_branch = len(outputs) // num_branches if not is_segmentation else 4
    boxes, class_probs, obj_conf, seg_coeffs = [], [], [], []

    for i in range(num_branches):
      box_dist = outputs[pair_per_branch * i]
      cls_prob = outputs[pair_per_branch * i + 1]

      decoded_boxes = self._box_process_v8(box_dist)
      boxes.append(decoded_boxes)
      class_probs.append(self._flatten(cls_prob))
      obj_conf.append(np.ones_like(class_probs[-1][:, :1], dtype=np.float32))

      if is_segmentation:
        seg_part = outputs[pair_per_branch * i + 3]  # Mask coefficients
        seg_coeffs.append(self._flatten(seg_part))

    boxes = np.concatenate([self._flatten(b) for b in boxes], axis=0)
    class_probs = np.concatenate(class_probs, axis=0)
    obj_conf = np.concatenate(obj_conf, axis=0).reshape(-1)

    if is_segmentation:
      seg_coeffs = np.concatenate(seg_coeffs, axis=0)

    class_max = np.max(class_probs, axis=-1)
    class_ids = np.argmax(class_probs, axis=-1)
    keep = class_max * obj_conf >= self.obj_threshold
    if not np.any(keep):
      return None, None, None, None

    boxes = boxes[keep]
    class_ids = class_ids[keep]
    scores = (class_max * obj_conf)[keep]

    if is_segmentation:
      seg_coeffs = seg_coeffs[keep]

    keep = self._nms(boxes, scores)
    if keep.size == 0:
      return None, None, None, None

    boxes_final = boxes[keep]
    scores_final = scores[keep]
    classes_final = class_ids[keep]

    # Process segmentation masks if available
    masks_final = None
    if is_segmentation and len(outputs) == 13:
      seg_coeffs_final = seg_coeffs[keep]
      proto = outputs[-1]  # Last output is mask prototypes [32, H/4, W/4]
      masks_final = self._process_masks(proto, seg_coeffs_final, boxes_final)

    return boxes_final, scores_final, classes_final, masks_final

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

  def _process_masks(self, proto: np.ndarray, coeffs: np.ndarray, boxes: np.ndarray, mask_threshold: float = 0.5) -> np.ndarray:
    """
    Generate instance segmentation masks from prototypes and coefficients.

    Args:
      proto: Mask prototypes [32, H/4, W/4] from RKNN output
      coeffs: Mask coefficients [N, 32] for N detections
      boxes: Bounding boxes [N, 4] in letterbox coordinates
      mask_threshold: Threshold for binarizing masks

    Returns:
      masks: [N, input_h, input_w] boolean masks at model input size (640×640)
    """
    n_masks, proto_h, proto_w = proto.shape
    proto_flat = proto.reshape(n_masks, -1)  # [32, H*W]

    # Matrix multiplication: [N, 32] @ [32, H*W] = [N, H*W]
    masks_raw = np.matmul(coeffs, proto_flat)
    masks_raw = _sigmoid(masks_raw)  # Apply sigmoid activation
    masks_raw = masks_raw.reshape(-1, proto_h, proto_w)  # [N, H/4, W/4]

    # Resize to model input size (640×640)
    input_h, input_w = self.input_size
    masks_resized = np.zeros((len(boxes), input_h, input_w), dtype=np.float32)

    for i in range(len(boxes)):
      mask = cv2.resize(masks_raw[i], (input_w, input_h), interpolation=cv2.INTER_LINEAR)
      masks_resized[i] = mask

    # Crop masks to bounding boxes (zero out pixels outside bbox)
    masks_cropped = self._crop_masks_to_boxes(masks_resized, boxes)

    # Binarize
    masks_binary = masks_cropped > mask_threshold
    return masks_binary

  def _crop_masks_to_boxes(self, masks: np.ndarray, boxes: np.ndarray) -> np.ndarray:
    """
    Crop segmentation masks to their corresponding bounding boxes.
    Zeros out all pixels outside the bbox for each mask.

    Args:
      masks: [N, H, W] masks at model input size
      boxes: [N, 4] bounding boxes (x1, y1, x2, y2) in letterbox coordinates

    Returns:
      cropped_masks: [N, H, W] masks with pixels outside bbox set to 0
    """
    n, h, w = masks.shape
    cropped = masks.copy()

    for i in range(n):
      x1, y1, x2, y2 = boxes[i]
      x1, y1 = max(0, int(x1)), max(0, int(y1))
      x2, y2 = min(w, int(x2)), min(h, int(y2))

      # Create mask for bbox region
      crop_mask = np.zeros((h, w), dtype=bool)
      crop_mask[y1:y2, x1:x2] = True

      # Zero out pixels outside bbox
      cropped[i] = cropped[i] * crop_mask

    return cropped

  def _scale_masks(self, src_shape: Tuple[int, int], masks: np.ndarray, boxes: np.ndarray, ratio: float, dwdh: Tuple[float, float]) -> np.ndarray:
    """
    Scale segmentation masks from letterbox coordinates to original image size.

    Args:
      src_shape: Original image (H, W)
      masks: [N, input_h, input_w] masks in letterbox coordinates
      boxes: [N, 4] bounding boxes already scaled to source coordinates
      ratio: Letterbox scale ratio
      dwdh: Letterbox padding (dw, dh)

    Returns:
      scaled_masks: [N, src_h, src_w] masks in original image coordinates
    """
    src_h, src_w = src_shape
    n = len(masks)
    scaled_masks = []

    for i in range(n):
      # Resize mask to match original image size
      mask_resized = cv2.resize(masks[i].astype(np.float32), (src_w, src_h), interpolation=cv2.INTER_LINEAR)

      # Crop to bounding box in original coordinates
      x1, y1, x2, y2 = boxes[i]
      x1, y1 = max(0, int(x1)), max(0, int(y1))
      x2, y2 = min(src_w, int(x2)), min(src_h, int(y2))

      # Create final mask cropped to bbox
      final_mask = np.zeros((src_h, src_w), dtype=bool)
      bbox_mask = mask_resized[y1:y2, x1:x2] > 0.5
      final_mask[y1:y2, x1:x2] = bbox_mask

      scaled_masks.append(final_mask)

    return np.array(scaled_masks, dtype=bool)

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
