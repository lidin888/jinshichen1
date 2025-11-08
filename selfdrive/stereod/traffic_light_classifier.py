#!/usr/bin/env python3
"""
Autoware-inspired traffic light color classifier for stereo detections.

This module mirrors the HSV filtering pipeline from
`perception/autoware_traffic_light_classifier` so we can reuse the proven
color-based heuristic on the RK3588 without pulling in the full ROS stack.

Usage:
  classifier = TrafficLightClassifier()
  state, confidence, metrics = classifier.classify(bgr_roi)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Tuple

import cv2
import numpy as np

TrafficLightResult = Tuple[str, float, Dict[str, float]]


@dataclass
class HSVThresholdConfig:
  green_min_h: int = 50
  green_min_s: int = 100
  green_min_v: int = 150
  green_max_h: int = 120
  green_max_s: int = 200
  green_max_v: int = 255

  yellow_min_h: int = 0
  yellow_min_s: int = 80
  yellow_min_v: int = 150
  yellow_max_h: int = 50
  yellow_max_s: int = 200
  yellow_max_v: int = 255

  red_min_h: int = 160
  red_min_s: int = 100
  red_min_v: int = 150
  red_max_h: int = 180
  red_max_s: int = 255
  red_max_v: int = 255


@dataclass
class TrafficLightClassifierConfig:
  hsv: HSVThresholdConfig = field(default_factory=HSVThresholdConfig)
  min_activation_ratio: float = 0.008  # Require at least 0.8% lit pixels
  min_pixels: int = 4                 # Skip extremely small ROIs
  confidence_norm: float = 20.0       # Matches Autoware's 20x20 heuristic
  erode_iterations: int = 1
  dilate_iterations: int = 1


class TrafficLightClassifier:
  """HSV threshold classifier that mimics Autoware's C++ implementation."""

  def __init__(self, config: TrafficLightClassifierConfig | None = None) -> None:
    self.config = config or TrafficLightClassifierConfig()
    self._update_thresholds()
    self._erode_kernel = np.array([[0, 1, 0],
                                   [1, 1, 1],
                                   [0, 1, 0]], dtype=np.uint8)
    self._dilate_kernel = np.ones((3, 3), dtype=np.uint8)

  def _update_thresholds(self) -> None:
    hsv = self.config.hsv
    self._ranges: Dict[str, Tuple[np.ndarray, np.ndarray]] = {
      'green': (
        np.array([hsv.green_min_h, hsv.green_min_s, hsv.green_min_v], dtype=np.uint8),
        np.array([hsv.green_max_h, hsv.green_max_s, hsv.green_max_v], dtype=np.uint8),
      ),
      'yellow': (
        np.array([hsv.yellow_min_h, hsv.yellow_min_s, hsv.yellow_min_v], dtype=np.uint8),
        np.array([hsv.yellow_max_h, hsv.yellow_max_s, hsv.yellow_max_v], dtype=np.uint8),
      ),
      'red': (
        np.array([hsv.red_min_h, hsv.red_min_s, hsv.red_min_v], dtype=np.uint8),
        np.array([hsv.red_max_h, hsv.red_max_s, hsv.red_max_v], dtype=np.uint8),
      ),
    }

  def classify(self, roi_bgr: np.ndarray) -> TrafficLightResult:
    """Return (state, confidence, debug_metrics) for the given ROI."""
    if roi_bgr is None or roi_bgr.size == 0:
      return "unknown", 0.0, {}

    h, w = roi_bgr.shape[:2]
    if h * w < self.config.min_pixels:
      return "unknown", 0.0, {"reason": "roi_too_small"}

    hsv = cv2.cvtColor(roi_bgr, cv2.COLOR_BGR2HSV)
    total_pixels = float(h * w)
    metrics: Dict[str, float] = {}

    best_state = "unknown"
    best_ratio = 0.0
    best_pixels = 0.0

    for state, (lower, upper) in self._ranges.items():
      mask = cv2.inRange(hsv, lower, upper)

      if self.config.erode_iterations > 0:
        mask = cv2.erode(mask, self._erode_kernel, iterations=self.config.erode_iterations)
      if self.config.dilate_iterations > 0:
        mask = cv2.dilate(mask, self._dilate_kernel, iterations=self.config.dilate_iterations)

      lit_pixels = float(cv2.countNonZero(mask))
      ratio = lit_pixels / total_pixels if total_pixels > 0 else 0.0
      metrics[f"{state}_ratio"] = ratio
      metrics[f"{state}_pixels"] = lit_pixels

      if ratio > best_ratio:
        best_ratio = ratio
        best_pixels = lit_pixels
        best_state = state

    if best_ratio < self.config.min_activation_ratio:
      return "unknown", 0.0, metrics

    confidence = min(1.0, best_pixels / (self.config.confidence_norm ** 2))
    metrics["best_state"] = best_state
    metrics["best_ratio"] = best_ratio
    metrics["confidence"] = confidence

    return best_state, confidence, metrics
