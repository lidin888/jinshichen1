#!/usr/bin/env python3
"""
Driving policy model using RKNNLite runtime on RK3588.

Wrapper for the driving policy model only, following the same pattern
as yolo_rknn.py, pp_liteseg_rknn.py for consistency across all camera pipelines.
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict

import numpy as np

try:
  from rknnlite.api import RKNNLite
  RKNN_AVAILABLE = True
except ImportError:
  RKNNLite = None
  RKNN_AVAILABLE = False


class DrivingPolicyRKNN:
  """Driving policy model RKNN wrapper (consistent with yolo_rknn.py pattern)."""

  def __init__(
      self,
      model_path: str | Path,
      use_npu_cores: str = "all",
  ) -> None:
    """Initialize driving policy RKNN model.

    Args:
      model_path: Path to driving_policy.rknn
      use_npu_cores: NPU cores to use - 'all', '0', '0,1', etc.
    """
    if not RKNN_AVAILABLE:
      raise ImportError("RKNNLite not available - install rknn-toolkit-lite2")

    self.model_path = Path(model_path)
    if not self.model_path.exists():
      raise FileNotFoundError(f"Policy RKNN model not found: {self.model_path}")

    self.rknn = RKNNLite(verbose=False)
    ret = self.rknn.load_rknn(str(self.model_path))
    if ret != 0:
      raise RuntimeError(f"Failed to load policy RKNN model: {self.model_path}")

    core_mask = self._parse_core_mask(use_npu_cores)
    ret = self.rknn.init_runtime(core_mask=core_mask)
    if ret != 0:
      raise RuntimeError(f"Failed to initialize policy RKNN runtime (cores={use_npu_cores})")

    print(f"✅ Driving policy RKNN loaded: {self.model_path.name} (cores={use_npu_cores})")

  @staticmethod
  def _parse_core_mask(use_npu_cores: str) -> int:
    """Parse NPU core specification (consistent with yolo_rknn.py)."""
    if use_npu_cores == "all":
      return RKNNLite.NPU_CORE_ALL
    mask = 0
    for token in use_npu_cores.split(","):
      token = token.strip()
      if token == "0":
        mask |= RKNNLite.NPU_CORE_0
      elif token == "1":
        mask |= RKNNLite.NPU_CORE_1
      elif token == "2":
        mask |= RKNNLite.NPU_CORE_2
    return mask or RKNNLite.NPU_CORE_ALL

  def infer(self, policy_inputs: Dict[str, np.ndarray]) -> np.ndarray:
    """Run policy inference (consistent with yolo_rknn.py pattern).

    Args:
      policy_inputs: Dict with keys matching policy model inputs (e.g., 'desire', 'features_buffer')

    Returns:
      policy_output as flattened numpy array
    """
    if self.rknn is None:
      raise RuntimeError("Policy RKNN not initialized")

    policy_input_list = [policy_inputs[key] for key in sorted(policy_inputs.keys())]
    policy_outputs = self.rknn.inference(inputs=policy_input_list)
    if not policy_outputs or len(policy_outputs) == 0:
      raise RuntimeError("Policy inference returned empty results")

    return policy_outputs[0].flatten()

  def close(self) -> None:
    """Release RKNN resources (consistent with yolo_rknn.py)."""
    if self.rknn is not None:
      self.rknn.release()
      self.rknn = None

  def __del__(self) -> None:
    """Cleanup on destruction (consistent with yolo_rknn.py)."""
    self.close()
