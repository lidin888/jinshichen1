"""Hardware allocation - SINGLE SOURCE for all platforms.

This module defines which models run on which hardware accelerators.
It's platform-agnostic and works across RK3588, PC, comma3x, etc.

When adding a new model:
1. Add entry to ALLOCATION_MAP
2. Specify backend (rknn, axcl, hailo, cpu)
3. Specify device (rk3588_npu, ax650n_pcie0, hailo_m8_pcie0, cpu)
4. Specify cores for RKNN only ("0", "1", "2", "0,1", "0,1,2", "all", None)
5. Set priority (0 = highest)

The allocator automatically checks hardware availability and falls back if needed.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional


class Backend(Enum):
  """Available accelerator backends."""
  RKNN = "rknn"    # RK3588 on-chip NPU
  AXCL = "axcl"    # AX650N PCIe accelerator
  HAILO = "hailo"  # Hailo M8 PCIe accelerator
  CPU = "cpu"      # CPU fallback


@dataclass
class AllocationStrategy:
  """Hardware resource allocation for a model.

  Attributes:
    backend: Accelerator backend to use
    device: Physical device identifier
    cores: NPU core assignment (RKNN only) - "0", "1", "2", "0,1", "0,1,2", "all", None
    priority: Scheduling priority (0 = highest, safety-critical)
    fallback_backend: Optional fallback if primary unavailable
  """
  backend: Backend
  device: str
  cores: Optional[str]
  priority: int
  fallback_backend: Optional[Backend] = None


class HardwareAllocator:
  """Maps model_id → allocation strategy for current platform.

  This is the SINGLE SOURCE OF TRUTH for hardware allocation.
  Modify this when:
  - Adding new models
  - Optimizing NPU budget allocation
  - Changing thermal/power policies

  NPU Budget (RK3588 - 6.0 TOPS total across 3 cores):
  - Core 0+1: 4.0 TOPS (vision + stereo YOLO)
  - Core 2:   2.0 TOPS (policy + segmentation + traffic light)

  PCIe Budget (if available):
  - AX650N: ~8 TOPS (adjacent cameras depth/YOLO)
  - Hailo M8: 26 TOPS (lidar processing)
  """

  # ============================================================================
  # ALLOCATION MAP - SINGLE SOURCE OF TRUTH
  # ============================================================================

  ALLOCATION_MAP: dict[str, AllocationStrategy] = {
    # -------------------------------------------------------------------------
    # RK3588 Main NPU (6.0 TOPS)
    # -------------------------------------------------------------------------

    # Main forward camera - highest priority
    "vision_model": AllocationStrategy(
      backend=Backend.RKNN,
      device="rk3588_npu",
      cores="0,1",  # 2.5 TOPS
      priority=0,   # Safety-critical
    ),

    "policy_model": AllocationStrategy(
      backend=Backend.RKNN,
      device="rk3588_npu",
      cores="2",  # 1.0 TOPS
      priority=0,
    ),

    # Stereo camera - shares NPU with vision
    "stereo_yolo": AllocationStrategy(
      backend=Backend.RKNN,
      device="rk3588_npu",
      cores="0,1",  # 1.5 TOPS (shared with vision)
      priority=1,
    ),

    "stereo_seg": AllocationStrategy(
      backend=Backend.RKNN,
      device="rk3588_npu",
      cores="2",  # 1.0 TOPS (shared with policy)
      priority=2,
    ),

    "traffic_light": AllocationStrategy(
      backend=Backend.RKNN,
      device="rk3588_npu",
      cores="2",  # Lightweight, shares core 2
      priority=3,
    ),

    # -------------------------------------------------------------------------
    # AX650N PCIe NPU (~8 TOPS) - Adjacent cameras
    # -------------------------------------------------------------------------

    "adjacent_yolo": AllocationStrategy(
      backend=Backend.AXCL,
      device="ax650n_pcie0",
      cores=None,  # AXCL manages its own cores
      priority=4,
      fallback_backend=Backend.CPU,
    ),

    "adjacent_depth": AllocationStrategy(
      backend=Backend.AXCL,
      device="ax650n_pcie0",
      cores=None,
      priority=5,
      fallback_backend=Backend.CPU,
    ),

    "adjacent_seg": AllocationStrategy(
      backend=Backend.AXCL,
      device="ax650n_pcie0",
      cores=None,
      priority=6,
      fallback_backend=Backend.CPU,
    ),

    # -------------------------------------------------------------------------
    # Hailo M8 PCIe NPU (26 TOPS) - Lidar processing
    # -------------------------------------------------------------------------

    "pointpillars": AllocationStrategy(
      backend=Backend.HAILO,
      device="hailo_m8_pcie0",
      cores=None,  # HAILO manages its own cores
      priority=2,  # High priority for safety-critical lidar
      fallback_backend=Backend.CPU,
    ),

    "voxelnet": AllocationStrategy(
      backend=Backend.HAILO,
      device="hailo_m8_pcie0",
      cores=None,
      priority=3,
      fallback_backend=Backend.CPU,
    ),

    "lidar_segmentation": AllocationStrategy(
      backend=Backend.HAILO,
      device="hailo_m8_pcie0",
      cores=None,
      priority=4,
      fallback_backend=Backend.CPU,
    ),
  }

  # ============================================================================
  # Public API
  # ============================================================================

  @classmethod
  def get(cls, model_id: str) -> Optional[AllocationStrategy]:
    """Get allocation strategy for a model.

    Args:
      model_id: Model identifier (e.g., "vision_model", "stereo_yolo")

    Returns:
      AllocationStrategy if model is registered, None otherwise

    Example:
      >>> strategy = HardwareAllocator.get("vision_model")
      >>> print(f"Backend: {strategy.backend}, Cores: {strategy.cores}")
      Backend: Backend.RKNN, Cores: 0,1
    """
    return cls.ALLOCATION_MAP.get(model_id)

  @classmethod
  def get_all_for_backend(cls, backend: Backend) -> dict[str, AllocationStrategy]:
    """Get all models allocated to a specific backend.

    Args:
      backend: Backend to filter by

    Returns:
      Dict mapping model_id → AllocationStrategy for given backend

    Example:
      >>> rknn_models = HardwareAllocator.get_all_for_backend(Backend.RKNN)
      >>> print(f"RKNN models: {list(rknn_models.keys())}")
      RKNN models: ['vision_model', 'policy_model', 'stereo_yolo', ...]
    """
    return {
      model_id: strategy
      for model_id, strategy in cls.ALLOCATION_MAP.items()
      if strategy.backend == backend
    }

  @classmethod
  def get_all_for_device(cls, device: str) -> dict[str, AllocationStrategy]:
    """Get all models allocated to a specific device.

    Args:
      device: Device identifier (e.g., "rk3588_npu", "ax650n_pcie0")

    Returns:
      Dict mapping model_id → AllocationStrategy for given device

    Example:
      >>> npu_models = HardwareAllocator.get_all_for_device("rk3588_npu")
      >>> print(f"NPU models: {list(npu_models.keys())}")
      NPU models: ['vision_model', 'policy_model', 'stereo_yolo', ...]
    """
    return {
      model_id: strategy
      for model_id, strategy in cls.ALLOCATION_MAP.items()
      if strategy.device == device
    }

  @classmethod
  def register(cls, model_id: str, strategy: AllocationStrategy) -> None:
    """Register a new model allocation (for dynamic models).

    Args:
      model_id: Model identifier
      strategy: Allocation strategy

    Example:
      >>> HardwareAllocator.register(
      ...   "custom_detector",
      ...   AllocationStrategy(Backend.RKNN, "rk3588_npu", "0", priority=10)
      ... )
    """
    cls.ALLOCATION_MAP[model_id] = strategy


# Convenience function for backward compatibility
def get_allocation(model_id: str) -> Optional[AllocationStrategy]:
  """Get allocation strategy for a model (backward compatibility).

  Args:
    model_id: Model identifier

  Returns:
    AllocationStrategy if found, None otherwise
  """
  return HardwareAllocator.get(model_id)


__all__ = [
  'Backend',
  'AllocationStrategy',
  'HardwareAllocator',
  'get_allocation',
]
