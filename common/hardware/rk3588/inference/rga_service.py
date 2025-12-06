#!/usr/bin/env python3
"""Shared RGA helper used by the inference manager.

DEPRECATED: This file is deprecated. Use common.hardware.rk3588.accel directly.
"""

from __future__ import annotations

from typing import Iterable, List, Sequence, Tuple

import numpy as np

# DEPRECATED: get_rga_pool removed - use simple RGA functions directly
from openpilot.common.hardware.rk3588.accel import (
  rga_resize,
  rga_resize_region,
)


class RGAService:
  """Thin wrapper around the shared RGA pool.

  DEPRECATED: Use rga_resize/rga_resize_region directly instead.
  """

  def __init__(self) -> None:
    pass  # No pool needed - direct RGA calls

  def _ensure_pool(self, width: int, height: int) -> None:
    pass  # No pool needed

  def resize_full(self, frame: np.ndarray, target_size: Tuple[int, int]) -> np.ndarray:
    self._ensure_pool(frame.shape[1], frame.shape[0])
    return rga_resize(frame, target_size)

  def resize_roi(self,
                 frame: np.ndarray,
                 bbox: Tuple[int, int, int, int],
                 target_size: Tuple[int, int]) -> np.ndarray:
    self._ensure_pool(frame.shape[1], frame.shape[0])
    return rga_resize_region(frame, bbox, target_size)

  def resize_batch(self,
                   frame: np.ndarray,
                   boxes: Sequence[Tuple[int, int, int, int]],
                   target_size: Tuple[int, int]) -> List[np.ndarray]:
    self._ensure_pool(frame.shape[1], frame.shape[0])
    crops: List[np.ndarray] = []
    for bbox in boxes:
      crops.append(rga_resize_region(frame, bbox, target_size))
    return crops
