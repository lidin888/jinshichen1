#!/usr/bin/env python3
"""
Monocular depth inference using AXCL Runtime (AX-M1 PCIe accelerator).

Uses Depth-Anything-V2 model compiled with Pulsar2 to .axmodel format.
Runs on AX-M1 PCIe accelerator via AXCLRTExecutionProvider.
"""
from __future__ import annotations

from pathlib import Path
from typing import Tuple

import cv2
import numpy as np

try:
  from axengine import InferenceSession
  AXENGINE_AVAILABLE = True
except ImportError:
  InferenceSession = None
  AXENGINE_AVAILABLE = False


class DepthAnythingAXCL:
  """Depth-Anything-V2 monocular depth estimation on AX-M1 PCIe accelerator."""

  def __init__(
      self,
      model_path: str | Path,
      input_size: Tuple[int, int] = (518, 518),
      scale_factor: float = 1.0,
      min_depth_m: float = 0.1,
      max_depth_m: float = 80.0,
  ) -> None:
    """
    Args:
      model_path: Path to .axmodel file (compiled Depth-Anything-V2)
      input_size: Model input dimensions (width, height)
      scale_factor: Multiply output depth by this factor
      min_depth_m: Minimum depth clip value (meters)
      max_depth_m: Maximum depth clip value (meters)
    """
    if not AXENGINE_AVAILABLE:
      raise ImportError(
        "axengine not available - install pyaxengine: "
        "pip install https://github.com/AXERA-TECH/pyaxengine/releases/download/0.1.3.rc1/axengine-0.1.3-py3-none-any.whl"
      )

    self.model_path = Path(model_path)
    if not self.model_path.exists():
      raise FileNotFoundError(f"AXCL model not found: {self.model_path}")

    self.input_size = (int(input_size[0]), int(input_size[1]))
    self.scale_factor = float(scale_factor)
    self.min_depth = float(min_depth_m)
    self.max_depth = float(max_depth_m)

    # Initialize AXCL session (AX-M1 PCIe accelerator)
    self.session = InferenceSession(
      str(self.model_path),
      providers=["AXCLRTExecutionProvider"]  # Use PCIe accelerator
    )

    # Get input/output metadata
    self.input_name = self.session.get_inputs()[0].name
    self.output_name = self.session.get_outputs()[0].name

    print(f"✅ Depth-Anything AXCL model loaded: {self.model_path.name}")
    print(f"   Input: {self.input_size}, Scale: {self.scale_factor}×, Range: {self.min_depth}-{self.max_depth}m")

  def preprocess(self, frame_bgr: np.ndarray) -> np.ndarray:
    """Preprocess frame to model input format.

    Args:
      frame_bgr: Input image in BGR format (H, W, 3)

    Returns:
      input_tensor: Model input (1, 3, H, W) normalized
    """
    # Resize to input size (square aspect ratio expected)
    resized = cv2.resize(frame_bgr, self.input_size, interpolation=cv2.INTER_LINEAR)

    # Convert BGR → RGB
    rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)

    # Normalize to [0, 1]
    normalized = rgb.astype(np.float32) / 255.0

    # Apply ImageNet normalization
    mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
    std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
    normalized = (normalized - mean) / std

    # Transpose to (1, 3, H, W)
    input_tensor = np.transpose(normalized, (2, 0, 1))[np.newaxis, ...]

    return input_tensor

  def postprocess(self, depth_raw: np.ndarray, target_shape: Tuple[int, int]) -> np.ndarray:
    """Postprocess depth map to original image size.

    Args:
      depth_raw: Raw depth output from model
      target_shape: (height, width) of original image

    Returns:
      depth_map: Depth map in meters (H, W) float32
    """
    # Remove batch dimension and ensure 2D
    depth = np.squeeze(depth_raw).astype(np.float32)
    if depth.ndim != 2:
      raise RuntimeError(f"Unexpected depth output shape: {depth_raw.shape}")

    # Apply scale factor
    depth = depth * self.scale_factor

    # Clip to valid range
    depth = np.clip(depth, self.min_depth, self.max_depth)

    # Resize to original image size
    h_target, w_target = target_shape
    depth_resized = cv2.resize(depth, (w_target, h_target), interpolation=cv2.INTER_LINEAR)

    return depth_resized

  def infer(self, frame_bgr: np.ndarray) -> np.ndarray:
    """Run monocular depth estimation on a single frame.

    Args:
      frame_bgr: Input image in BGR format (H, W, 3)

    Returns:
      depth_map: Depth map in meters (H, W) float32, same size as input
    """
    original_shape = frame_bgr.shape[:2]
    input_tensor = self.preprocess(frame_bgr)

    # Run inference on AX-M1 PCIe accelerator
    outputs = self.session.run([self.output_name], {self.input_name: input_tensor})
    depth_raw = outputs[0]

    # Postprocess to original size
    depth_map = self.postprocess(depth_raw, original_shape)

    return depth_map

  def close(self) -> None:
    """Release resources."""
    if self.session is not None:
      del self.session
      self.session = None

  def __del__(self) -> None:
    self.close()
