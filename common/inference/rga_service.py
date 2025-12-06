#!/usr/bin/env python3
"""Shared RGA helper used by the inference manager."""

from __future__ import annotations

from typing import Iterable, List, Sequence, Tuple

import numpy as np

from common.platform.accel import get_rga_pool
from openpilot.common.rga_interface import (
  rga_resize,
  rga_resize_region,
)


class RGAService:
  """Thin wrapper around the shared RGA pool."""

  def __init__(self) -> None:
    self._pool = None

  def _ensure_pool(self, width: int, height: int) -> None:
    if self._pool is None:
      self._pool = get_rga_pool(width, height)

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
