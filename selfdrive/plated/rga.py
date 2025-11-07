#!/usr/bin/env python3
"""RGA-backed helpers for plated overlays driven by the shared pool."""

from __future__ import annotations

from typing import Tuple

import cv2
import numpy as np

from openpilot.common.rga_interface import (
  rga_resize,
  rga_resize_region,
  RGA_AVAILABLE as CORE_RGA_AVAILABLE,
)

__all__ = ["PlateRGAInterface", "RGA_ACCEL_AVAILABLE"]

RGA_ACCEL_AVAILABLE = CORE_RGA_AVAILABLE


class PlateRGAInterface:
  """Provides hardware-accelerated crop + resize patterned after lubancat samples."""

  def __init__(self) -> None:
    self.hw_available = RGA_ACCEL_AVAILABLE

  def crop_and_resize(self, frame: np.ndarray, bbox: Tuple[int, int, int, int],
                      dst_size: Tuple[int, int]) -> np.ndarray:
    if self.hw_available:
      try:
        return rga_resize_region(frame, bbox, dst_size, input_format="BGR")
      except Exception:
        self.hw_available = False

    x1, y1, x2, y2 = bbox
    x1 = max(0, min(x1, frame.shape[1] - 1))
    y1 = max(0, min(y1, frame.shape[0] - 1))
    x2 = max(x1 + 1, min(x2, frame.shape[1]))
    y2 = max(y1 + 1, min(y2, frame.shape[0]))
    crop = frame[y1:y2, x1:x2]
    if crop.size == 0:
      return np.zeros((dst_size[1], dst_size[0], 3), dtype=np.uint8)
    return cv2.resize(crop, dst_size, interpolation=cv2.INTER_LINEAR)

  def resize_frame(self, frame: np.ndarray, dst_size: Tuple[int, int]) -> np.ndarray:
    if self.hw_available:
      try:
        return rga_resize(frame, dst_size, input_format="BGR")
      except Exception:
        self.hw_available = False
    return cv2.resize(frame, dst_size, interpolation=cv2.INTER_LINEAR)

  def create_zoom_overlay(self, frame: np.ndarray, bbox: Tuple[int, int, int, int],
                          zoom_factor: float = 2.0) -> np.ndarray:
    annotated = frame.copy()
    x1, y1, x2, y2 = bbox
    padding = int(min(x2 - x1, y2 - y1) * 0.15)
    padded = (
      max(0, x1 - padding),
      max(0, y1 - padding),
      min(frame.shape[1], x2 + padding),
      min(frame.shape[0], y2 + padding),
    )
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

    target = annotated[oy:oy + overlay_h, ox:ox + overlay_w]
    alpha = 0.85
    blended = cv2.addWeighted(target, 1 - alpha, crop, alpha, 0)
    annotated[oy:oy + overlay_h, ox:ox + overlay_w] = blended
    cv2.rectangle(annotated, (ox, oy), (ox + overlay_w, oy + overlay_h), (255, 255, 255), 2)
    cv2.putText(annotated, f"{zoom_factor:.1f}x", (ox + 6, oy + 20),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
    return annotated
