"""RK3588 RGA Module — Pure Python resize using cv2.

Lubancat-aligned implementation:
- cv2.resize() (NEON-accelerated on ARM)
- Stateless functions (no session/handle management)
- Self-contained (no external compilation needed)

Usage:
    from openpilot.common.hardware.rk3588.rga import resize, resize_letterbox

    # Simple resize
    resized = resize(frame, 640, 640)

    # YOLO letterbox resize with padding
    letterboxed, ratio, (dw, dh) = resize_letterbox(frame, 640, 640)

Note:
    cv2.resize() on ARM uses NEON SIMD hardware acceleration.
    Future: Could add librga ctypes wrapper if benchmarks show 2x+ speedup needed.
"""

from __future__ import annotations

import cv2
import numpy as np


def resize(src: np.ndarray, width: int, height: int) -> np.ndarray:
  """Resize image using cv2 (NEON-accelerated on ARM).

  Args:
      src: Input image (H, W, C) BGR/RGB format
      width: Target width
      height: Target height

  Returns:
      Resized image (height, width, C)
  """
  if src.size == 0:
    return np.zeros((height, width, 3), dtype=np.uint8)

  return cv2.resize(src, (width, height), interpolation=cv2.INTER_LINEAR)


def resize_letterbox(
  src: np.ndarray,
  width: int = 640,
  height: int = 640,
  pad_color: tuple[int, int, int] = (114, 114, 114),
) -> tuple[np.ndarray, float, tuple[int, int]]:
  """Resize with letterbox padding for YOLO/detection models.

  Maintains aspect ratio and pads to target size.

  Args:
      src: Input image (H, W, C)
      width: Target width
      height: Target height
      pad_color: Padding color (B, G, R), default gray

  Returns:
      Tuple of (padded_image, ratio, (pad_w, pad_h))
  """
  h, w = src.shape[:2]

  # Compute scale ratio
  ratio = min(width / w, height / h)
  new_w, new_h = int(round(w * ratio)), int(round(h * ratio))

  # Resize
  resized = resize(src, new_w, new_h)

  # Compute padding
  dw = (width - new_w) // 2
  dh = (height - new_h) // 2

  # Create padded output
  padded = np.full((height, width, 3), pad_color, dtype=np.uint8)
  padded[dh : dh + new_h, dw : dw + new_w] = resized

  return padded, ratio, (dw, dh)


def crop_and_resize(
  src: np.ndarray,
  bbox: tuple[int, int, int, int],
  width: int,
  height: int,
) -> np.ndarray:
  """Crop region of interest and resize.

  Args:
      src: Input image (H, W, C)
      bbox: Bounding box as (x1, y1, x2, y2)
      width: Target width
      height: Target height

  Returns:
      Cropped and resized region
  """
  x1, y1, x2, y2 = bbox

  # Clamp to image bounds
  h, w = src.shape[:2]
  x1 = max(0, min(x1, w - 1))
  y1 = max(0, min(y1, h - 1))
  x2 = max(x1 + 1, min(x2, w))
  y2 = max(y1 + 1, min(y2, h))

  # Crop and resize
  roi = src[y1:y2, x1:x2]
  return resize(roi, width, height)


__all__ = ['resize', 'resize_letterbox', 'crop_and_resize']
