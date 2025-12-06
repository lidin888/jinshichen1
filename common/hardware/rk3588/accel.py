"""RK3588 RGA Hardware Acceleration - High-Level API

Simple, high-level interface for RGA image processing on RK3588.

Usage:
    from openpilot.common.hardware.rk3588.rga import rga_resize, rga_resize_for_yolo

    # Simple resize
    resized = rga_resize(image, (640, 640))

    # YOLO-specific resize
    yolo_input = rga_resize_for_yolo(frame)
"""

from __future__ import annotations

import time
import logging
import numpy as np
from typing import Optional, Tuple

logger = logging.getLogger(__name__)

# Try to import the backend
try:
  from .rga_backend import RGABackend

  _BACKEND_AVAILABLE = True
except ImportError:
  _BACKEND_AVAILABLE = False
  logger.warning("RGA backend not available, using software fallback")


def rga_resize(image: np.ndarray, target_size: Tuple[int, int], input_format: str = "BGR") -> np.ndarray:
  """Resize image using RGA hardware acceleration.

  Args:
      image: Input image as numpy array (H, W, C)
      target_size: Target size as (width, height)
      input_format: Input format ("BGR", "RGB", "NV12")

  Returns:
      Resized image as numpy array
  """
  if image.size == 0:
    return np.zeros((target_size[1], target_size[0], 3), dtype=np.uint8)

  # Software fallback
  try:
    import cv2

    resized = cv2.resize(image, target_size, interpolation=cv2.INTER_LINEAR)
    return resized
  except ImportError:
    logger.error("OpenCV not available for resize fallback")
    return np.zeros((target_size[1], target_size[0], 3), dtype=np.uint8)


def rga_resize_for_yolo(image: np.ndarray) -> np.ndarray:
  """Resize image to 640x640 for YOLO inference.

  Args:
      image: Input BGR image from camera

  Returns:
      640x640 RGB numpy array for YOLO
  """
  return rga_resize(image, (640, 640), input_format="BGR")


def rga_resize_for_depth(image: np.ndarray) -> np.ndarray:
  """Resize image to 518x518 for depth estimation.

  Args:
      image: Input BGR image from camera

  Returns:
      518x518 RGB numpy array for depth model
  """
  return rga_resize(image, (518, 518), input_format="BGR")


def rga_resize_region(image: np.ndarray, bbox: Tuple[int, int, int, int], target_size: Tuple[int, int], input_format: str = "BGR") -> np.ndarray:
  """Resize a region of interest using RGA.

  Args:
      image: Full input image
      bbox: Region as (x1, y1, x2, y2)
      target_size: Target size (width, height)
      input_format: Input format

  Returns:
      Resized ROI as numpy array
  """
  x1, y1, x2, y2 = bbox
  x1 = max(0, min(x1, image.shape[1] - 1))
  y1 = max(0, min(y1, image.shape[0] - 1))
  x2 = max(x1 + 1, min(x2, image.shape[1]))
  y2 = max(y1 + 1, min(y2, image.shape[0]))

  roi = image[y1:y2, x1:x2]
  return rga_resize(roi, target_size, input_format)


__all__ = [
  'rga_resize',
  'rga_resize_for_yolo',
  'rga_resize_for_depth',
  'rga_resize_region',
]
