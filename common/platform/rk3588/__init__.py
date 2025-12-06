"""RK3588 platform configuration.

This module provides RK3588-specific configuration for inference allocation,
performance policies, and platform optimizations.
"""

from openpilot.common.platform.rk3588.inference_allocation import (
    RK3588InferenceAllocator,
    AllocationStrategy,
)
from openpilot.common.platform.rk3588.performance_policy import (
    RK3588PerformancePolicy,
    PerformanceMode,
    PerformancePolicy,
)

__all__ = [
    # Inference allocation
    'RK3588InferenceAllocator',
    'AllocationStrategy',
    
    # Performance policies  
    'RK3588PerformancePolicy',
    'PerformanceMode',
    'PerformancePolicy',
]