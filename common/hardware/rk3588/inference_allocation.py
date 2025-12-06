"""RK3588 inference allocation - DEPRECATED.

⚠️ DEPRECATED: This file is deprecated and will be removed.
Use common/hardware/allocation.py instead for the single source allocation map.

This file now just provides backward compatibility wrappers that delegate
to the new unified allocation system.

Migration guide:
  # Old (deprecated):
  from openpilot.common.hardware.rk3588.inference_allocation import get_platform_allocator
  allocator = get_platform_allocator()

  # New (preferred):
  from openpilot.common.hardware.allocation import HardwareAllocator
  strategy = HardwareAllocator.get(model_id)
"""

from typing import Optional

from openpilot.common.hardware.allocation import (
  AllocationStrategy,
  Backend,
  HardwareAllocator,
)


# ============================================================================
# Backward Compatibility Wrappers
# ============================================================================


class RK3588InferenceAllocator:
  """DEPRECATED: Use common.hardware.allocation.HardwareAllocator instead.

  This class now delegates to the unified HardwareAllocator.
  """

  @classmethod
  def get_allocation(cls, model_id: str) -> Optional[AllocationStrategy]:
    """DEPRECATED: Use HardwareAllocator.get() instead."""
    return HardwareAllocator.get(model_id)

  @classmethod
  def apply_allocation(cls, spec) -> object:
    """DEPRECATED: Apply platform-specific allocation to a ModelSpec.

    This is a backward compatibility wrapper. The new system applies
    allocation directly in the InferenceManager.
    """
    strategy = HardwareAllocator.get(spec.model_id)
    if strategy is None:
      # No platform-specific allocation, use defaults from registry
      return spec

    # Map new Backend enum to old format if needed
    backend_map = {
      Backend.RKNN: "rknn",
      Backend.AXCL: "axcl",
      Backend.HAILO: "hailo",
      Backend.CPU: "cpu",
    }

    # Override with platform allocation
    spec.backend = strategy.backend
    spec.cores = strategy.cores or spec.cores
    spec.priority = strategy.priority

    # Add platform-specific metadata
    spec.metadata['device'] = strategy.device
    spec.metadata['memory_strategy'] = "dmabuf" if strategy.backend == Backend.RKNN else "default"
    spec.metadata['fallback_backend'] = strategy.fallback_backend

    return spec


def get_platform_allocator():
  """DEPRECATED: Use HardwareAllocator directly.

  Returns:
    RK3588InferenceAllocator for backward compatibility
  """
  return RK3588InferenceAllocator


__all__ = [
  'AllocationStrategy',
  'RK3588InferenceAllocator',
  'get_platform_allocator',
]
