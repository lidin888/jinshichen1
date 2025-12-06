"""RKNN Runtime - Simple wrapper following lubancat proven pattern.

This module provides a clean Python interface to RKNNLite following the
proven patterns from lubancat reference examples.

Key principles (from lubancat):
1. Direct RKNNLite SDK calls - no unnecessary abstraction
2. Core selection via core_mask parameter
3. Simple lifecycle: load → init → infer → release
4. No complex pooling, scheduling, or task queuing

Usage:
  >>> runtime = RKNNRuntime("/path/to/model.rknn", cores="0,1")
  >>> outputs = runtime.infer(image_array)
  >>> runtime.release()

Reference:
  ~/lubancat/lubancat_ai_manual_code/dev_env/rknn_toolkit_lite2/examples/
"""

from __future__ import annotations

import logging
import platform
from pathlib import Path
from typing import Optional

import numpy as np

logger = logging.getLogger(__name__)

# Import RKNNLite (conditionally for testing on non-RK3588 platforms)
try:
  from rknnlite.api import RKNNLite

  RKNN_AVAILABLE = True
except ImportError:
  RKNN_AVAILABLE = False
  RKNNLite = None
  logger.warning("RKNNLite not available - RKNN inference disabled")


# ============================================================================
# Device Detection (from lubancat pattern)
# ============================================================================

DEVICE_COMPATIBLE_NODE = '/proc/device-tree/compatible'


def detect_platform() -> str:
  """Detect hardware platform following lubancat pattern.

  Returns:
    "RK3588", "RK3566_RK3568", "RK3562", or system name

  Example:
    >>> detect_platform()
    'RK3588'
  """
  system = platform.system()
  machine = platform.machine()
  os_machine = f"{system}-{machine}"

  if os_machine == 'Linux-aarch64':
    try:
      with open(DEVICE_COMPATIBLE_NODE) as f:
        device_compatible_str = f.read()
        if 'rk3588' in device_compatible_str:
          return 'RK3588'
        elif 'rk3562' in device_compatible_str:
          return 'RK3562'
        else:
          return 'RK3566_RK3568'
    except IOError:
      logger.error(f'Failed to read device node {DEVICE_COMPATIBLE_NODE}')
      return os_machine
  else:
    return os_machine


# ============================================================================
# Core Mask Mapping
# ============================================================================

# Map string core specifications to RKNNLite core masks
# Based on RK3588 architecture: 3 NPU cores @ 2 TOPS each = 6 TOPS total
CORE_MASK_MAP = {
  # Single cores
  "0": 1,     # RKNNLite.NPU_CORE_0 = 1
  "1": 2,     # RKNNLite.NPU_CORE_1 = 2
  "2": 4,     # RKNNLite.NPU_CORE_2 = 4

  # Dual cores
  "0,1": 3,   # RKNNLite.NPU_CORE_0_1 = 3
  "0,2": 5,   # RKNNLite.NPU_CORE_0_2 = 5
  "1,2": 6,   # RKNNLite.NPU_CORE_1_2 = 6

  # Triple cores
  "0,1,2": 7,  # RKNNLite.NPU_CORE_0_1_2 = 7
  "all": 7,    # RKNNLite.NPU_CORE_ALL = 7
}


def parse_core_mask(cores: Optional[str]) -> int:
  """Convert core string to RKNNLite core mask.

  Args:
    cores: Core specification ("0", "1", "2", "0,1", "0,1,2", "all", None)

  Returns:
    RKNNLite core mask integer

  Example:
    >>> parse_core_mask("0,1")
    3  # RKNNLite.NPU_CORE_0_1
  """
  if cores is None or cores == "all":
    return CORE_MASK_MAP["all"]

  # Normalize and lookup
  normalized = cores.strip().lower()
  if normalized in CORE_MASK_MAP:
    return CORE_MASK_MAP[normalized]

  # Default to all cores if invalid
  logger.warning(f"Invalid core specification '{cores}', using all cores")
  return CORE_MASK_MAP["all"]


# ============================================================================
# RKNN Runtime
# ============================================================================


class RKNNRuntime:
  """Simple RKNN runtime following lubancat proven pattern.

  Wraps RKNNLite with minimal abstraction. Lifecycle:
  1. __init__: Create instance, load model, init runtime
  2. infer: Run inference
  3. release: Clean up resources

  No complex pooling, scheduling, or task queuing - just direct SDK calls.
  """

  def __init__(
    self,
    model_path: str,
    cores: Optional[str] = "all",
    target_platform: Optional[str] = None,
  ):
    """Initialize RKNN runtime.

    Args:
      model_path: Path to .rknn model file
      cores: NPU cores to use ("0", "1", "2", "0,1", "0,1,2", "all", None)
      target_platform: Override platform detection (for testing)

    Raises:
      RuntimeError: If RKNNLite not available or model load fails
      FileNotFoundError: If model file not found
    """
    if not RKNN_AVAILABLE:
      raise RuntimeError(
        "RKNNLite not available. Install rknn-toolkit-lite2:\n"
        "  pip install rknn-toolkit-lite2"
      )

    self.model_path = Path(model_path)
    if not self.model_path.exists():
      raise FileNotFoundError(f"RKNN model not found: {model_path}")

    self.cores = cores
    self.platform = target_platform or detect_platform()
    self.rknn = RKNNLite()
    self.initialized = False

    # Load model (lubancat pattern step 2)
    logger.info(f"Loading RKNN model: {self.model_path.name}")
    ret = self.rknn.load_rknn(str(self.model_path))
    if ret != 0:
      raise RuntimeError(f"Failed to load RKNN model: {model_path} (error {ret})")

    # Init runtime (lubancat pattern step 3)
    self._init_runtime()

    logger.info(
      f"✅ RKNN runtime initialized: {self.model_path.name} "
      f"(platform={self.platform}, cores={self.cores})"
    )

  def _init_runtime(self) -> None:
    """Initialize RKNN runtime environment.

    On RK3588, uses core_mask to specify which NPU cores to use.
    On other platforms, uses default initialization.
    """
    if self.platform == 'RK3588':
      # RK3588-specific: use core mask for multi-core NPU
      core_mask = parse_core_mask(self.cores)
      logger.debug(f"Initializing RK3588 NPU with core_mask={core_mask} (cores={self.cores})")
      ret = self.rknn.init_runtime(core_mask=core_mask)
    else:
      # Other platforms: default initialization
      logger.debug(f"Initializing {self.platform} runtime (no core mask)")
      ret = self.rknn.init_runtime()

    if ret != 0:
      raise RuntimeError(f"Failed to initialize RKNN runtime (error {ret})")

    self.initialized = True

  def infer(self, inputs: np.ndarray | list[np.ndarray]) -> list[np.ndarray]:
    """Run inference on RKNN NPU.

    Args:
      inputs: Input array(s) - single numpy array or list of arrays

    Returns:
      List of output arrays (one per output tensor)

    Raises:
      RuntimeError: If runtime not initialized or inference fails

    Example:
      >>> img = cv2.imread("image.jpg")
      >>> img = cv2.resize(img, (640, 640))
      >>> outputs = runtime.infer(img)
      >>> print(f"Output shapes: {[out.shape for out in outputs]}")
    """
    if not self.initialized:
      raise RuntimeError("RKNN runtime not initialized")

    # Normalize inputs to list format (RKNNLite expects list)
    if isinstance(inputs, np.ndarray):
      inputs = [inputs]

    # Run inference (lubancat pattern step 4)
    outputs = self.rknn.inference(inputs=inputs)

    if outputs is None:
      raise RuntimeError("RKNN inference failed - returned None")

    return outputs

  def release(self) -> None:
    """Release RKNN resources.

    Safe to call multiple times. After release, infer() will raise RuntimeError.
    """
    if self.initialized and self.rknn is not None:
      self.rknn.release()
      self.initialized = False
      logger.debug(f"Released RKNN runtime: {self.model_path.name}")

  def __del__(self):
    """Destructor - ensure resources are released."""
    self.release()

  def __enter__(self):
    """Context manager entry."""
    return self

  def __exit__(self, exc_type, exc_val, exc_tb):
    """Context manager exit - releases resources."""
    self.release()


# ============================================================================
# Convenience Functions
# ============================================================================


def create_runtime(
  model_path: str,
  cores: Optional[str] = "all",
) -> Optional[RKNNRuntime]:
  """Create RKNN runtime with error handling.

  Args:
    model_path: Path to .rknn model
    cores: NPU cores to use

  Returns:
    RKNNRuntime instance if successful, None if failed

  Example:
    >>> runtime = create_runtime("/path/to/yolov8.rknn", cores="0,1")
    >>> if runtime:
    ...   outputs = runtime.infer(image)
  """
  try:
    return RKNNRuntime(model_path, cores)
  except Exception as e:
    logger.error(f"Failed to create RKNN runtime: {e}")
    return None


__all__ = [
  'RKNNRuntime',
  'create_runtime',
  'detect_platform',
  'parse_core_mask',
  'RKNN_AVAILABLE',
]
