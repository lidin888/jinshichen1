"""RK3588 NPU Runtime — Minimal RKNN wrapper following lubancat pattern.

Direct RKNNLite SDK calls with minimal abstraction.
Lifecycle: load → init → infer → release

Usage:
  from openpilot.common.hardware.rk3588.npu import RKNNRuntime

  runtime = RKNNRuntime("/path/to/model.rknn", cores="0,1")
  outputs = runtime.infer(image_array)
  runtime.release()

Reference:
  ~/lubancat/lubancat_ai_manual_code/dev_env/rknn_toolkit_lite2/examples/
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import numpy as np

# Import RKNNLite (conditionally for testing on non-RK3588 platforms)
try:
  from rknnlite.api import RKNNLite
  RKNN_AVAILABLE = True
except ImportError:
  RKNN_AVAILABLE = False
  RKNNLite = None


# ============================================================================
# Core Mask Mapping
# ============================================================================

# Map string core specifications to RKNNLite core masks
# Based on RK3588 architecture: 3 NPU cores @ 2 TOPS each = 6 TOPS total
CORE_MASK_MAP = {
  "0": 1, "1": 2, "2": 4,           # Single cores
  "0,1": 3, "0,2": 5, "1,2": 6,     # Dual cores
  "0,1,2": 7, "all": 7,             # Triple cores / all
}


def parse_core_mask(cores: Optional[str]) -> int:
  """Convert core string to RKNNLite core mask integer."""
  if cores is None or cores == "all":
    return 7
  return CORE_MASK_MAP.get(cores.strip().lower(), 7)


# ============================================================================
# RKNN Runtime
# ============================================================================


class RKNNRuntime:
  """Minimal RKNN runtime following lubancat proven pattern.

  No complex pooling, scheduling, or task queuing - just direct SDK calls.
  """

  def __init__(self, model_path: str, cores: Optional[str] = "all"):
    """Initialize RKNN runtime.

    Args:
      model_path: Path to .rknn model file
      cores: NPU cores to use ("0", "1", "2", "0,1", "0,1,2", "all", None)

    Raises:
      RuntimeError: If RKNNLite not available or model load fails
      FileNotFoundError: If model file not found
    """
    if not RKNN_AVAILABLE:
      raise RuntimeError("RKNNLite not available")

    model_path = Path(model_path)
    if not model_path.exists():
      raise FileNotFoundError(f"RKNN model not found: {model_path}")

    self.rknn = RKNNLite()

    # Load model
    ret = self.rknn.load_rknn(str(model_path))
    if ret != 0:
      raise RuntimeError(f"load_rknn failed: {ret}")

    # Init runtime with core mask
    core_mask = parse_core_mask(cores)
    ret = self.rknn.init_runtime(core_mask=core_mask)
    if ret != 0:
      raise RuntimeError(f"init_runtime failed: {ret}")

  def infer(self, inputs: np.ndarray | list[np.ndarray]) -> list[np.ndarray]:
    """Run inference on RKNN NPU.

    Args:
      inputs: Input array(s) - single numpy array or list of arrays

    Returns:
      List of output arrays (one per output tensor)
    """
    if isinstance(inputs, np.ndarray):
      inputs = [inputs]

    outputs = self.rknn.inference(inputs=inputs)
    if outputs is None:
      raise RuntimeError("RKNN inference failed")

    return outputs

  def release(self) -> None:
    """Release RKNN resources."""
    if self.rknn is not None:
      self.rknn.release()

  def __del__(self):
    """Destructor - ensure resources are released."""
    self.release()

  def __enter__(self):
    """Context manager entry."""
    return self

  def __exit__(self, exc_type, exc_val, exc_tb):
    """Context manager exit."""
    self.release()


__all__ = ['RKNNRuntime', 'parse_core_mask', 'RKNN_AVAILABLE']
