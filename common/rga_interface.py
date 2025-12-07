"""Lightweight RGA interface shim with CPU fallbacks.

Provides the same helpers referenced by downstream daemons but does not require
librga to be present. Patterned after LubanCat simplicity: crop + resize via cv2.
"""

from typing import Tuple

import numpy as np


def rga_resize_region(frame: np.ndarray, bbox: Tuple[int, int, int, int], target_size: Tuple[int, int], input_format: str = "BGR") -> np.ndarray:
  """
  Crop a region and resize it to target_size. CPU fallback so host builds work
  without librga; if librga acceleration is desired, it can be added underneath.
  """
  import cv2

  x1, y1, x2, y2 = bbox
  h, w = frame.shape[:2]
  x1 = max(0, min(x1, w))
  x2 = max(x1, min(x2, w))
  y1 = max(0, min(y1, h))
  y2 = max(y1, min(y2, h))

  crop = frame[y1:y2, x1:x2]
  if crop.size == 0:
    return np.zeros((target_size[1], target_size[0], 3), dtype=frame.dtype)

  return cv2.resize(crop, target_size, interpolation=cv2.INTER_LINEAR)
