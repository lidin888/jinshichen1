#!/usr/bin/env python3
"""RGA-backed helpers for plated overlays driven by the shared pool."""

from __future__ import annotations

from typing import Tuple, Optional

import cv2
import numpy as np

from openpilot.common.hardware.rk3588.rga import HardwareTransform

__all__ = ["PlateRGAInterface"]


class PlateRGAInterface:
  """Provides hardware-accelerated crop + resize using HardwareTransform."""

  def __init__(self) -> None:
    self.rga = HardwareTransform()
    self.hw_available = self.rga.available

  def crop_and_resize(self, frame: np.ndarray, bbox: Tuple[int, int, int, int], dst_size: Tuple[int, int]) -> np.ndarray:
    """
    Crop and resize using RGA if available, otherwise fallback to cv2.
    Note: RGA requires DMA-BUF input for zero-copy. If frame is numpy array,
    HardwareTransform will handle copy-to-buffer internally (less efficient but works).
    """
    x1, y1, x2, y2 = bbox
    x1 = max(0, min(x1, frame.shape[1] - 1))
    y1 = max(0, min(y1, frame.shape[0] - 1))
    x2 = max(x1 + 1, min(x2, frame.shape[1]))
    y2 = max(y1 + 1, min(y2, frame.shape[0]))

    # RGA expects x, y, w, h
    src_box = (x1, y1, x2 - x1, y2 - y1)

    # Try hardware path
    if self.hw_available:
      # HardwareTransform.transform handles crop (src_box) and resize (dst_size)
      # It returns a numpy view of the result
      res = self.rga.transform(frame, src_box, dst_size)
      if res is not None:
        return res

    # Fallback to CPU
    crop = frame[y1:y2, x1:x2]
    if crop.size == 0:
      return np.zeros((dst_size[1], dst_size[0], 3), dtype=np.uint8)
    return cv2.resize(crop, dst_size, interpolation=cv2.INTER_LINEAR)

  def resize_frame(self, frame: np.ndarray, dst_size: Tuple[int, int]) -> np.ndarray:
    if self.hw_available:
      res = self.rga.transform(frame, (0, 0, frame.shape[1], frame.shape[0]), dst_size)
      if res is not None:
        return res
    return cv2.resize(frame, dst_size, interpolation=cv2.INTER_LINEAR)

  def create_zoom_overlay(self, frame: np.ndarray, bbox: Tuple[int, int, int, int], zoom_factor: float = 2.0) -> np.ndarray:
    annotated = frame.copy()
    x1, y1, x2, y2 = bbox
    padding = int(min(x2 - x1, y2 - y1) * 0.15)
    padded = (
      max(0, x1 - padding),
      max(0, y1 - padding),
      min(frame.shape[1], x2 + padding),
      min(frame.shape[0], y2 + padding),
    )

    # Use our accelerated crop_and_resize
    crop = self.crop_and_resize(frame, padded, (240, 120))

    overlay_w = crop.shape[1]
    overlay_h = crop.shape[0]
    margin = 24
    ox = max(margin, frame.shape[1] - overlay_w - margin)
    oy = margin
    if ox + overlay_w > frame.shape[1]:
      ox = max(0, frame.shape[1] - overlay_w)
    if oy + overlay_h > frame.shape[0]:
      oy = max(0, frame.shape[0] - overlay_h)

    target = annotated[oy : oy + overlay_h, ox : ox + overlay_w]
    alpha = 0.85
    # Ensure crop matches target size (in case of edge cases)
    if crop.shape != target.shape:
      crop = cv2.resize(crop, (target.shape[1], target.shape[0]))

    blended = cv2.addWeighted(target, 1 - alpha, crop, alpha, 0)
    annotated[oy : oy + overlay_h, ox : ox + overlay_w] = blended
    cv2.rectangle(annotated, (ox, oy), (ox + overlay_w, oy + overlay_h), (255, 255, 255), 2)
    cv2.putText(annotated, f"{zoom_factor:.1f}x", (ox + 6, oy + 20), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
    return annotated
