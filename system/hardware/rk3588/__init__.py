"""
RK3588 GPU/NPU Pool Central Infrastructure
Complete implementation following lubancat reference patterns
"""

# Core pool infrastructure
from .gpu_npu_pool import (
    RK3588ComputePool,
    ComputeTask,
    ComputeDevice,
    TaskPriority,
    TaskStatus,
    ComputeDeviceType,
    get_compute_pool,
    initialize_compute_pool,
    shutdown_compute_pool
)

# Multi-core NPU scheduler
from .npu_scheduler import (
    RK3588NPUScheduler,
    NPUWorkloadType,
    NPUCoreStatus,
    get_npu_scheduler,
    initialize_npu_scheduler,
    shutdown_npu_scheduler
)

# DMA-BUF zero-copy integration
from .dmabuf_integration import (
    RK3588DMABufIntegration,
    DMABufHeapType,
    DMABufFlags,
    get_dmabuf_integration,
    initialize_dmabuf_integration,
    shutdown_dmabuf_integration
)

# Performance monitoring
from .pool_monitoring import (
    RK3588PoolPerformanceMonitor,
    PoolPerformanceMetrics,
    DeviceHealthMetrics,
    get_pool_monitor,
    initialize_pool_monitoring,
    stop_pool_monitoring
)

# Main infrastructure integration
from .pool_integration import (
    RK3588PoolInfrastructure,
    get_infrastructure,
    initialize_infrastructure,
    shutdown_infrastructure
)

# Version information
__version__ = "1.0.0"
__author__ = "EnhancedOpenpilot Team"
__description__ = "RK3588 GPU/NPU Pool Central Infrastructure with lubancat optimizations"

# Convenience functions for quick setup
def quick_setup(config: dict = None) -> RK3588PoolInfrastructure:
    """
    Quick setup function for RK3588 pool infrastructure
    
    Args:
        config: Optional configuration dictionary
        
    Returns:
        Configured and started infrastructure instance
    """
    default_config = {
        'pool_workers': 4,
        'max_queue_size': 100,
        'enable_npu_scheduler': True,
        'enable_dmabuf': True,
        'enable_monitoring': True,
        'auto_optimization': True,
        'thermal_management': True
    }
    
    if config:
        default_config.update(config)
    
    return initialize_infrastructure(default_config)

def shutdown():
    """Shutdown all infrastructure components"""
    shutdown_infrastructure()

# Export all public components
__all__ = [
    # Core classes
    'RK3588ComputePool',
    'RK3588NPUScheduler', 
    'RK3588DMABufIntegration',
    'RK3588PoolPerformanceMonitor',
    'RK3588PoolInfrastructure',
    
    # Data classes
    'ComputeTask',
    'ComputeDevice',
    'PoolPerformanceMetrics',
    'DeviceHealthMetrics',
    
    # Enums
    'TaskPriority',
    'TaskStatus',
    'ComputeDeviceType',
    'NPUWorkloadType',
    'NPUCoreStatus',
    'DMABufHeapType',
    'DMABufFlags',
    
    # Initialization functions
    'get_compute_pool',
    'initialize_compute_pool',
    'shutdown_compute_pool',
    'get_npu_scheduler',
    'initialize_npu_scheduler',
    'shutdown_npu_scheduler',
    'get_dmabuf_integration',
    'initialize_dmabuf_integration',
    'shutdown_dmabuf_integration',
    'get_pool_monitor',
    'initialize_pool_monitoring',
    'stop_pool_monitoring',
    'get_infrastructure',
    'initialize_infrastructure',
    'shutdown_infrastructure',
    
    # Convenience functions
    'quick_setup',
    'shutdown',
    
    # Version info
    '__version__',
    '__author__',
    '__description__'
]

# Print initialization message
print("🚀 RK3588 GPU/NPU Pool Infrastructure loaded")
print(f"📋 Version: {__version__}")
print(f"👥 Author: {__author__}")
print(f"📝 Description: {__description__}")
print("💡 Use 'quick_setup()' for rapid initialization")
print("🔧 Use 'initialize_infrastructure()' for custom configuration")