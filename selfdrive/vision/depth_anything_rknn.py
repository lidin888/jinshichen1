#!/usr/bin/env python3
"""
Monocular depth inference using an RKNN-converted DepthAnything v2 model.
"""
from __future__ import annotations

from pathlib import Path
from typing import Tuple

import cv2
import numpy as np

try:
  from rknnlite.api import RKNNLite
  RKNN_AVAILABLE = True
except ImportError:
  RKNNLite = None
  RKNN_AVAILABLE = False


class DepthAnythingRKNN:
  def __init__(
      self,
      model_path: str | Path,
      input_size: Tuple[int, int] = (512, 288),
      scale_factor: float = 1.0,
      min_depth_m: float = 0.1,
      max_depth_m: float = 80.0,
  ) -> None:
    if not RKNN_AVAILABLE:
      raise ImportError("RKNNLite not available - install rknn-toolkit-lite2 on the device")

    self.model_path = Path(model_path)
    if not self.model_path.exists():
      raise FileNotFoundError(f"DepthAnything RKNN model not found: {self.model_path}")

    self.input_size = (int(input_size[0]), int(input_size[1]))
    self.scale_factor = float(scale_factor)
    self.min_depth = float(min_depth_m)
    self.max_depth = float(max_depth_m)

    self.rknn = RKNNLite(verbose=False)
    ret = self.rknn.load_rknn(str(self.model_path))
    if ret != 0:
      raise RuntimeError(f"Failed to load DepthAnything RKNN model: {self.model_path}")

    ret = self.rknn.init_runtime(core_mask=RKNNLite.NPU_CORE_ALL)
    if ret != 0:
      raise RuntimeError("Failed to initialize DepthAnything RKNN runtime")

    print(f"✅ DepthAnything RKNN model loaded: {self.model_path.name} input={self.input_size}")

  def close(self) -> None:
    if self.rknn is not None:
      self.rknn.release()
      self.rknn = None

  def __del__(self) -> None:
    self.close()

  def infer(self, frame_bgr: np.ndarray) -> np.ndarray:
    """Return a depth map (float32 meters) the same size as the input frame."""
    if self.rknn is None:
      raise RuntimeError("DepthAnything RKNN runtime not initialized")

    h_src, w_src = frame_bgr.shape[:2]
    resized = cv2.resize(cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB), self.input_size, interpolation=cv2.INTER_LINEAR)
    input_tensor = resized.astype(np.float32)

    outputs = self.rknn.inference(inputs=[input_tensor])
    if not outputs:
      raise RuntimeError("DepthAnything RKNN inference returned no outputs")

    depth_raw = outputs[0]
    depth = np.squeeze(depth_raw).astype(np.float32)
    if depth.ndim != 2:
      raise RuntimeError(f"Unexpected depth output shape: {depth_raw.shape}")

    depth = depth * self.scale_factor
    depth = np.clip(depth, self.min_depth, self.max_depth)
    depth_resized = cv2.resize(depth, (w_src, h_src), interpolation=cv2.INTER_LINEAR)
    return depth_resized
