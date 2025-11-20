#!/usr/bin/env python3
"""Shared V4L2 exposure controller for USB webcams."""

from __future__ import annotations

import subprocess
import threading
from typing import Dict, Optional

import numpy as np


DEFAULT_NORMAL_PRESET = {
  "auto_exposure": 3,
  "exposure_time_absolute": 156,
  "gain": 0,
  "brightness": 0,
  "contrast": 32,
  "backlight_compensation": 1,
}

DEFAULT_LOW_LIGHT_PRESET = {
  "auto_exposure": 1,
  "exposure_time_absolute": 800,
  "gain": 90,
  "brightness": 16,
  "contrast": 40,
  "backlight_compensation": 2,
}

DEFAULT_HIGHLIGHT_PRESET = {
  "auto_exposure": 1,
  "exposure_time_absolute": 80,
  "gain": 0,
  "brightness": -8,
  "contrast": 28,
  "backlight_compensation": 0,
}


class ExposureController:
  """Applies V4L2 control presets based on luminance/hilight statistics."""

  def __init__(self,
               device_path: str,
               width: int,
               height: int,
               normal_preset: Optional[Dict[str, int]] = None,
               low_light_preset: Optional[Dict[str, int]] = None,
               highlight_preset: Optional[Dict[str, int]] = None):
    self.device_path = device_path
    self.width = width
    self.height = height
    self.normal_preset = normal_preset or DEFAULT_NORMAL_PRESET
    self.low_light_preset = low_light_preset or DEFAULT_LOW_LIGHT_PRESET
    self.highlight_preset = highlight_preset or DEFAULT_HIGHLIGHT_PRESET
    self.low_luma_threshold = 45.0
    self.high_luma_clear_threshold = 70.0
    self.highlight_ratio_threshold = 0.10
    self.highlight_luma_threshold = 235
    self.low_trigger_frames = 12
    self.low_clear_frames = 20
    self.highlight_trigger_frames = 6
    self.highlight_clear_frames = 15

    self.low_counter = 0
    self.low_clear_counter = 0
    self.highlight_counter = 0
    self.highlight_clear_counter = 0
    self.current_mode = "normal"
    self.last_mean_luma = 0.0
    self.lock = threading.Lock()

  def set_device_path(self, device_path: str) -> None:
    with self.lock:
      self.device_path = device_path

  def set_geometry(self, width: int, height: int) -> None:
    with self.lock:
      self.width = width
      self.height = height

  def update_from_nv12(self, frame: np.ndarray, width: Optional[int] = None, height: Optional[int] = None) -> float:
    with self.lock:
      w = width or self.width
      h = height or self.height
      plane_len = w * h
      if plane_len <= 0 or frame.size < plane_len:
        return self.last_mean_luma
      y_plane = frame[:plane_len].reshape((h, w))
      return self._update_from_luma_locked(y_plane)

  def update_from_luma(self, y_plane: np.ndarray) -> float:
    with self.lock:
      return self._update_from_luma_locked(y_plane)

  def _update_from_luma_locked(self, y_plane: np.ndarray) -> float:
    if y_plane.size == 0:
      return self.last_mean_luma

    mean_luma = float(np.mean(y_plane))
    highlight_ratio = float(np.mean(y_plane >= self.highlight_luma_threshold))
    self.last_mean_luma = mean_luma

    if mean_luma < self.low_luma_threshold:
      self.low_counter += 1
      self.low_clear_counter = 0
      if self.current_mode != "low" and self.low_counter >= self.low_trigger_frames:
        self._apply_preset(self.low_light_preset, "low")
    elif highlight_ratio >= self.highlight_ratio_threshold:
      self.highlight_counter += 1
      self.highlight_clear_counter = 0
      if self.current_mode != "highlight" and self.highlight_counter >= self.highlight_trigger_frames:
        self._apply_preset(self.highlight_preset, "highlight")
    else:
      self.low_counter = max(0, self.low_counter - 1)
      self.highlight_counter = max(0, self.highlight_counter - 1)
      if self.current_mode == "low":
        self.low_clear_counter += 1
        if self.low_clear_counter >= self.low_clear_frames and mean_luma >= self.high_luma_clear_threshold:
          self._apply_preset(self.normal_preset, "normal")
      elif self.current_mode == "highlight":
        self.highlight_clear_counter += 1
        if self.highlight_clear_counter >= self.highlight_clear_frames and highlight_ratio < self.highlight_ratio_threshold / 2:
          self._apply_preset(self.normal_preset, "normal")

    return mean_luma

  def _apply_preset(self, preset: Dict[str, int], mode: str) -> None:
    if not self.device_path:
      return
    cmd = ["v4l2-ctl", "-d", self.device_path]
    for ctrl, value in preset.items():
      cmd.extend(["-c", f"{ctrl}={value}"])
    try:
      subprocess.run(cmd, check=True, timeout=2.0, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
      self.current_mode = mode
    except FileNotFoundError:
      self.current_mode = mode
    except subprocess.SubprocessError:
      pass
