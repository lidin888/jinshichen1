#!/usr/bin/env python3
"""
YOLOv8n-seg inference using AXCL Runtime (AX-M1 PCIe accelerator).

Uses pyaxengine with AXCLRTExecutionProvider for M.2 compute card inference.
Supports instance segmentation (bounding boxes + pixel masks).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple

import cv2
import numpy as np

try:
  from axengine import InferenceSession
  AXENGINE_AVAILABLE = True
except ImportError:
  InferenceSession = None
  AXENGINE_AVAILABLE = False


@dataclass
class Detection:
  """Single object detection with optional segmentation mask."""
  class_id: int
  class_name: str
  confidence: float
  bbox: Tuple[int, int, int, int]  # x1, y1, x2, y2
  mask: np.ndarray | None = None  # H×W binary mask (optional)


class YoloAXCLDetector:
  """YOLOv8n-seg detector using AXCL Runtime on AX-M1 PCIe accelerator."""

  def __init__(
      self,
      model_path: str | Path,
      model_format: str = "yolov8",
      input_size: Tuple[int, int] = (640, 640),
      obj_threshold: float = 0.25,
      nms_threshold: float = 0.45,
      class_names: List[str] | None = None,
  ) -> None:
    """
    Args:
      model_path: Path to .axmodel file (compiled with Pulsar2)
      model_format: "yolov8" or "yolov5" (different output format)
      input_size: Model input dimensions (width, height)
      obj_threshold: Confidence threshold for detections
      nms_threshold: NMS IoU threshold
      class_names: List of class names (default: COCO 80 classes)
    """
    if not AXENGINE_AVAILABLE:
      raise ImportError(
        "axengine not available - install pyaxengine: "
        "pip install https://github.com/AXERA-TECH/pyaxengine/releases/download/0.1.3.rc1/axengine-0.1.3-py3-none-any.whl"
      )

    self.model_path = Path(model_path)
    if not self.model_path.exists():
      raise FileNotFoundError(f"AXCL model not found: {self.model_path}")

    self.model_format = model_format.lower()
    if self.model_format not in ("yolov5", "yolov8"):
      raise ValueError(f"Unsupported model format: {model_format}")

    self.input_size = (int(input_size[0]), int(input_size[1]))
    self.obj_threshold = float(obj_threshold)
    self.nms_threshold = float(nms_threshold)

    # Default COCO 80 classes
    self.class_names = class_names or [
      "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat",
      "traffic light", "fire hydrant", "stop sign", "parking meter", "bench", "bird", "cat",
      "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe", "backpack",
      "umbrella", "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard", "sports ball",
      "kite", "baseball bat", "baseball glove", "skateboard", "surfboard", "tennis racket",
      "bottle", "wine glass", "cup", "fork", "knife", "spoon", "bowl", "banana", "apple",
      "sandwich", "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair",
      "couch", "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse",
      "remote", "keyboard", "cell phone", "microwave", "oven", "toaster", "sink", "refrigerator",
      "book", "clock", "vase", "scissors", "teddy bear", "hair drier", "toothbrush"
    ]

    # Initialize AXCL session (AX-M1 PCIe accelerator)
    self.session = InferenceSession(
      str(self.model_path),
      providers=["AXCLRTExecutionProvider"]  # Use PCIe accelerator
    )

    # Get input/output metadata
    self.input_name = self.session.get_inputs()[0].name
    self.output_names = [output.name for output in self.session.get_outputs()]

    print(f"✅ YOLO AXCL model loaded: {self.model_path.name}")
    print(f"   Format: {self.model_format}, Input: {self.input_size}, Outputs: {len(self.output_names)}")

  def preprocess(self, frame_bgr: np.ndarray) -> Tuple[np.ndarray, float, Tuple[int, int]]:
    """Preprocess frame to model input format.

    Returns:
      input_tensor: Model input (1, 3, H, W) normalized [0, 1]
      scale: Resize scale factor
      pad: (pad_w, pad_h) padding applied
    """
    h_src, w_src = frame_bgr.shape[:2]
    input_w, input_h = self.input_size

    # Letterbox resize (maintain aspect ratio with padding)
    scale = min(input_w / w_src, input_h / h_src)
    new_w, new_h = int(w_src * scale), int(h_src * scale)
    resized = cv2.resize(frame_bgr, (new_w, new_h), interpolation=cv2.INTER_LINEAR)

    # Pad to target size (center alignment)
    pad_w = (input_w - new_w) // 2
    pad_h = (input_h - new_h) // 2
    padded = np.full((input_h, input_w, 3), 114, dtype=np.uint8)  # Gray padding
    padded[pad_h:pad_h + new_h, pad_w:pad_w + new_w] = resized

    # Convert to RGB and normalize [0, 1]
    rgb = cv2.cvtColor(padded, cv2.COLOR_BGR2RGB)
    normalized = rgb.astype(np.float32) / 255.0

    # Transpose to (1, 3, H, W)
    input_tensor = np.transpose(normalized, (2, 0, 1))[np.newaxis, ...]

    return input_tensor, scale, (pad_w, pad_h)

  def postprocess_yolov8_seg(
      self,
      outputs: List[np.ndarray],
      scale: float,
      pad: Tuple[int, int],
      original_shape: Tuple[int, int]
  ) -> List[Detection]:
    """Postprocess YOLOv8-seg outputs (detection + segmentation).

    YOLOv8-seg outputs:
      - output[0]: (1, 116, 8400) = [x, y, w, h, conf, cls0...cls79, mask0...mask31]
      - output[1]: (1, 32, 160, 160) = mask prototypes

    Returns:
      List of detections with bounding boxes and masks
    """
    if len(outputs) < 2:
      raise ValueError(f"YOLOv8-seg requires 2 outputs, got {len(outputs)}")

    predictions = outputs[0][0]  # (116, 8400)
    proto_masks = outputs[1][0]  # (32, 160, 160)

    # Extract components
    boxes = predictions[:4, :].T  # (8400, 4) - [x, y, w, h]
    scores = predictions[4, :]  # (8400,) - objectness
    class_probs = predictions[5:85, :].T  # (8400, 80) - class probabilities
    mask_coeffs = predictions[85:, :].T  # (8400, 32) - mask coefficients

    # Filter by confidence
    class_ids = np.argmax(class_probs, axis=1)
    confidences = scores * np.max(class_probs, axis=1)
    mask = confidences > self.obj_threshold

    boxes = boxes[mask]
    confidences = confidences[mask]
    class_ids = class_ids[mask]
    mask_coeffs = mask_coeffs[mask]

    if len(boxes) == 0:
      return []

    # Convert boxes from [cx, cy, w, h] to [x1, y1, x2, y2]
    x1 = boxes[:, 0] - boxes[:, 2] / 2
    y1 = boxes[:, 1] - boxes[:, 3] / 2
    x2 = boxes[:, 0] + boxes[:, 2] / 2
    y2 = boxes[:, 1] + boxes[:, 3] / 2

    # Apply NMS
    indices = cv2.dnn.NMSBoxes(
      boxes.tolist(),
      confidences.tolist(),
      self.obj_threshold,
      self.nms_threshold
    )

    if len(indices) == 0:
      return []

    detections = []
    pad_w, pad_h = pad
    h_orig, w_orig = original_shape

    for idx in indices:
      idx = int(idx) if isinstance(idx, (list, np.ndarray)) else idx

      # Scale bbox back to original image coordinates
      bbox = [
        int((x1[idx] - pad_w) / scale),
        int((y1[idx] - pad_h) / scale),
        int((x2[idx] - pad_w) / scale),
        int((y2[idx] - pad_h) / scale),
      ]
      # Clip to image bounds
      bbox = [
        max(0, min(bbox[0], w_orig)),
        max(0, min(bbox[1], h_orig)),
        max(0, min(bbox[2], w_orig)),
        max(0, min(bbox[3], h_orig)),
      ]

      # Generate segmentation mask
      mask_coeff = mask_coeffs[idx]  # (32,)
      mask_pred = np.matmul(mask_coeff, proto_masks.reshape(32, -1))  # (160×160,)
      mask_pred = mask_pred.reshape(160, 160)
      mask_pred = 1 / (1 + np.exp(-mask_pred))  # Sigmoid

      # Resize mask to bbox size
      mask_h, mask_w = bbox[3] - bbox[1], bbox[2] - bbox[0]
      if mask_h > 0 and mask_w > 0:
        mask_resized = cv2.resize(mask_pred, (mask_w, mask_h), interpolation=cv2.INTER_LINEAR)
        mask_binary = (mask_resized > 0.5).astype(np.uint8)
      else:
        mask_binary = None

      class_id = int(class_ids[idx])
      detections.append(Detection(
        class_id=class_id,
        class_name=self.class_names[class_id] if class_id < len(self.class_names) else f"class_{class_id}",
        confidence=float(confidences[idx]),
        bbox=tuple(bbox),
        mask=mask_binary,
      ))

    return detections

  def detect(self, frame_bgr: np.ndarray) -> List[Detection]:
    """Run detection on a single frame.

    Args:
      frame_bgr: Input image in BGR format (H, W, 3)

    Returns:
      List of detections with bounding boxes and masks
    """
    original_shape = frame_bgr.shape[:2]
    input_tensor, scale, pad = self.preprocess(frame_bgr)

    # Run inference on AX-M1 PCIe accelerator
    outputs = self.session.run(self.output_names, {self.input_name: input_tensor})

    # Postprocess
    if self.model_format == "yolov8":
      return self.postprocess_yolov8_seg(outputs, scale, pad, original_shape)
    else:
      raise NotImplementedError(f"YOLOv5-seg postprocessing not yet implemented")

  def close(self) -> None:
    """Release resources."""
    if self.session is not None:
      del self.session
      self.session = None

  def __del__(self) -> None:
    self.close()
