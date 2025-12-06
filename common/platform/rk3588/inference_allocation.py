"""RK3588 inference allocation strategy.

This module defines which models run on which NPU cores/devices
and configures memory allocation strategies for optimal performance.
"""

from dataclasses import dataclass
from typing import Dict, Optional

from common.platform.registry import get_platform

from openpilot.common.inference.types import Backend, ModelSpec


@dataclass
class AllocationStrategy:
    """Hardware resource allocation for a model."""
    backend: Backend              # RKNN, AXCL, HAILO, CPU
    device: Optional[str]         # "main_npu", "pcie_axcl", "pcie_hailo", "cpu"
    cores: Optional[str]          # "0,1", "2", "all", None (for non-RKNN backends)
    memory_strategy: str          # "dmabuf", "mmap", "default"
    priority: int                 # Scheduling priority (0=highest)
    fallback_device: Optional[str] = None


class RK3588InferenceAllocator:
    """Defines inference allocation strategy for RK3588 platform.

    This is the SINGLE SOURCE OF TRUTH for how models are allocated
    to RK3588 hardware resources. Modify this when:
    - Adding new models
    - Optimizing NPU budget allocation
    - Changing thermal/power policies
    """

    # NPU Budget (6.0 TOPS total across 3 cores)
    # Core 0-1: 4.0 TOPS (vision + stereo YOLO)
    # Core 2:   2.0 TOPS (policy + segmentation + traffic light)

    ALLOCATION_MAP: Dict[str, AllocationStrategy] = {
        # Main forward camera - RK3588 Main NPU
        "vision_model": AllocationStrategy(
            backend=Backend.RKNN,
            device="main_npu",
            cores="0,1",              # 2.5 TOPS
            memory_strategy="dmabuf",
            priority=0,               # Highest priority
        ),

        "policy_model": AllocationStrategy(
            backend=Backend.RKNN,
            device="main_npu",
            cores="2",                # 1.0 TOPS
            memory_strategy="dmabuf",
            priority=0,
        ),

        # Stereo camera - RK3588 Main NPU
        "stereo_yolo": AllocationStrategy(
            backend=Backend.RKNN,
            device="main_npu",
            cores="0,1",              # 1.5 TOPS (shared with vision)
            memory_strategy="dmabuf",
            priority=1,
        ),

        "stereo_seg": AllocationStrategy(
            backend=Backend.RKNN,
            device="main_npu",
            cores="2",                # 1.0 TOPS (shared with policy)
            memory_strategy="dmabuf",
            priority=2,
        ),

        "traffic_light": AllocationStrategy(
            backend=Backend.RKNN,
            device="main_npu",
            cores="2",                # Lightweight, shares core 2
            memory_strategy="dmabuf",
            priority=3,
        ),

        # Adjacent lane cameras - AX650N PCIe NPU (left/right forward cameras)
        "adjacent_yolo": AllocationStrategy(
            backend=Backend.AXCL,
            device="pcie_axcl",       # AX650N PCIe accelerator
            cores=None,               # AXCL manages its own cores
            memory_strategy="default",
            priority=4,
        ),

        "adjacent_depth": AllocationStrategy(
            backend=Backend.AXCL,
            device="pcie_axcl",
            cores=None,
            memory_strategy="default",
            priority=5,
        ),

        "adjacent_seg": AllocationStrategy(
            backend=Backend.AXCL,
            device="pcie_axcl",
            cores=None,
            memory_strategy="default",
            priority=6,
        ),

        # Redundant models (fallback on PCIe if main NPU overloaded)
        "stereo_yolo_redundant": AllocationStrategy(
            backend=Backend.AXCL,
            device="pcie_axcl",
            cores=None,
            memory_strategy="default",
            priority=1,
            fallback_device="main_npu",
        ),

        # Lidar processing - HAILO M8 PCIe NPU (26 TOPS)
        "pointpillars": AllocationStrategy(
            backend=Backend.HAILO,
            device="pcie_hailo",      # HAILO M8 PCIe accelerator
            cores=None,               # HAILO manages its own cores
            memory_strategy="default",
            priority=2,               # High priority for safety-critical lidar
        ),

        "voxelnet": AllocationStrategy(
            backend=Backend.HAILO,
            device="pcie_hailo",
            cores=None,
            memory_strategy="default",
            priority=3,
        ),

        "lidar_segmentation": AllocationStrategy(
            backend=Backend.HAILO,
            device="pcie_hailo",
            cores=None,
            memory_strategy="default",
            priority=4,
        ),
    }

    @classmethod
    def get_allocation(cls, model_id: str) -> Optional[AllocationStrategy]:
        """Get allocation strategy for a model."""
        return cls.ALLOCATION_MAP.get(model_id)

    @classmethod
    def apply_allocation(cls, spec: ModelSpec) -> ModelSpec:
        """Apply platform-specific allocation to a ModelSpec.

        This is called by InferenceManager before loading a model.
        It overrides the generic ModelSpec with platform-specific allocation.
        """
        strategy = cls.get_allocation(spec.model_id)
        if strategy is None:
            # No platform-specific allocation, use defaults from registry
            return spec

        # Override with platform allocation
        spec.backend = strategy.backend
        spec.cores = strategy.cores or spec.cores
        spec.priority = strategy.priority

        # Add platform-specific metadata
        spec.metadata['device'] = strategy.device
        spec.metadata['memory_strategy'] = strategy.memory_strategy
        spec.metadata['fallback_device'] = strategy.fallback_device

        return spec


def get_platform_allocator():
    """Return an allocator for the current platform (rk3588 today)."""
    name = get_platform().name
    if name == "rk3588":
        return RK3588InferenceAllocator
    return RK3588InferenceAllocator  # default until new platforms are added
