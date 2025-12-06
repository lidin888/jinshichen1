"""Platform configuration layer for EnhancedPilot."""

from common.platform.registry import get_platform
from common.platform.rk3588.inference_allocation import RK3588InferenceAllocator


def get_platform_allocator():
    """Get the platform-specific inference allocator."""
    name = get_platform().name
    if name == "rk3588":
        return RK3588InferenceAllocator()
    # Default to RK3588 until new platform allocators are added
    return RK3588InferenceAllocator()

__all__ = ["get_platform_allocator"]
