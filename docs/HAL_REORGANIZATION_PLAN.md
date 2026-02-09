# Hardware Abstraction Layer (HAL) Reorganization Plan

**Date**: 2024-12-06
**Scope**: Comprehensive HAL restructuring for multi-platform support (RK3588, RK3688, future hardware)
**Key Insight**: Inference allocation is hardware-specific and should be part of platform configuration layer

---

## Executive Summary

This plan reorganizes EnhancedOpenPilot's hardware abstraction layer to support multiple hardware platforms and accelerators by:

1. **Establishing clear layering** - HAL → Platform Config → Inference → Application
2. **Hardware-specific inference allocation** - Core assignment, device selection, memory strategy per platform
3. **Multi-accelerator support** - RK3588 NPU, AXCL PCIe (AX650N), HAILO PCIe M8, CPU fallback
4. **Consolidating scattered code** - V4L2, RGA, NPU code into unified HAL structure
5. **Future-proof design** - Easy addition of new platforms/accelerators without changing application code

### Current Hardware Topology (RK3588)

```
┌─────────────────────────────────────────────────────────────┐
│                    RK3588 SoC Platform                      │
├─────────────────────────────────────────────────────────────┤
│ Main NPU (6 TOPS)      │ Used by: modeld, stereod           │
│ - 3× 2 TOPS cores      │ Models: vision, policy, YOLO, seg  │
├─────────────────────────────────────────────────────────────┤
│ RGA (HW accelerator)   │ Image preprocessing (resize, crop) │
│ MPP (HW encoder)       │ Video encoding (H.264/H.265)       │
│ GPU (Mali-G610)        │ UI rendering, backup compute       │
├─────────────────────────────────────────────────────────────┤
│ CSI Cameras (2×)       │ Road (OX03C10) + Stereo (OX03C10)  │
│ USB Cameras (3×)       │ Driver-facing, Left lane, Right ln │
└─────────────────────────────────────────────────────────────┘
```

**Camera Configuration**:
- **Road (CSI)**: Main forward camera for driving (vision/policy models)
- **Stereo (CSI)**: Stereo depth camera for 3D object detection
- **Driver (USB)**: Driver-facing camera for monitoring driver state (driverd)
- **Left (USB)**: Front-forward left camera for adjacent left lane monitoring
- **Right (USB)**: Front-forward right camera for adjacent right lane monitoring

**Note**: Left/Right cameras are **NOT traditional blindspot cameras**. They are forward-facing cameras angled to see adjacent lanes for lane-change assistance and adjacent vehicle detection.

```
                              ↓ PCIe
┌─────────────────────────────────────────────────────────────┐
│           PCIe Accelerators (External Cards)                │
├─────────────────────────────────────────────────────────────┤
│ AXCL (AX650N) ~3 TOPS  │ Used by: leftd, rightd             │
│                        │ Adjacent lane vehicle detection    │
├─────────────────────────────────────────────────────────────┤
│ HAILO M8 (26 TOPS)     │ Used by: voxeld (future)           │
│                        │ Models: PointPillars, VoxelNet     │
│                        │ Lidar point cloud processing       │
└─────────────────────────────────────────────────────────────┘
                              ↓ Ethernet (GMAC)
┌─────────────────────────────────────────────────────────────┐
│                    Lidar Sensors (Future)                   │
├─────────────────────────────────────────────────────────────┤
│ Hesai Pandar QT64      │ 64-line mechanical lidar           │
│ RoboSense RS-M1        │ MEMS solid-state lidar             │
│                        │ Both connect via Ethernet (GMAC)   │
└─────────────────────────────────────────────────────────────┘
```

### Inference Allocation Strategy (RK3588)

| Daemon    | Model             | Backend | Device      | Cores   | TOPS | Purpose                     |
|-----------|-------------------|---------|-------------|---------|------|-----------------------------|
| modeld    | vision_model      | RKNN    | main_npu    | 0,1     | 2.5  | Forward camera vision       |
| modeld    | policy_model      | RKNN    | main_npu    | 2       | 1.0  | Driving policy              |
| stereod   | stereo_yolo       | RKNN    | main_npu    | 0,1     | 1.5  | Vehicle detection           |
| stereod   | stereo_seg        | RKNN    | main_npu    | 2       | 1.0  | Road segmentation           |
| leftd     | adjacent_yolo     | AXCL    | pcie_axcl   | N/A     | 1.0  | Left lane vehicle detect    |
| leftd     | adjacent_depth    | AXCL    | pcie_axcl   | N/A     | 1.0  | Left lane depth estimation  |
| rightd    | adjacent_yolo     | AXCL    | pcie_axcl   | N/A     | 1.0  | Right lane vehicle detect   |
| rightd    | adjacent_depth    | AXCL    | pcie_axcl   | N/A     | 1.0  | Right lane depth estimation |
| voxeld    | pointpillars      | HAILO   | pcie_hailo  | N/A     | 13   | Lidar 3D detection          |
| voxeld    | voxelnet          | HAILO   | pcie_hailo  | N/A     | 13   | Lidar segmentation          |

**NPU Budget**:
- **Main NPU (6.0 TOPS)**: Fully utilized by modeld + stereod
- **AXCL PCIe (~3 TOPS)**: Shared by leftd + rightd
- **HAILO M8 (26 TOPS)**: Reserved for voxeld (lidar processing)
- **No conflicts**: Each daemon has dedicated accelerator allocation

---

## Current Problems

### 1. Inference Allocation is Hardcoded Per Model
**Problem**: `inference_registry.yaml` hardcodes NPU cores per model:
```yaml
- id: vision_model
  cores: "0,1"    # ← Hardcoded for RK3588's 3-core NPU
- id: policy_model
  cores: "2"      # ← What if RK3688 has 6 cores?
```

**Impact**:
- Can't reuse model configs across hardware platforms
- Can't switch allocation strategies (power-saving, performance, thermal-aware)
- Tightly couples model definition to hardware topology

### 2. Camera Code Scattered Across Multiple Locations
**Current locations**:
- `selfdrive/camerad/v4l2.py` - Main V4L2 implementation
- `common/v4l2/v4l2_core.py` - Core V4L2 with DMA-BUF
- `common/v4l2/usb.py` - USB camera helper
- Each daemon (camerad, webcamd, leftd, rightd) has own V4L2 code

**Impact**: Code duplication, inconsistent patterns

### 3. RGA Code Duplicated
**Current locations**:
- `common/rga_pool.py` - RGA pool singleton
- `common/rga_interface.py` - High-level wrapper
- `common/hwaccel/rga/backend.py` - Backend abstraction

**Impact**: Multiple implementations doing similar things

### 4. No Clear HAL Layering
**Current state**:
- HAL interface exists (`system/hardware/base.py`)
- RK3588 implementation moved to `common/hardware/rk3588/`
- But camera, RGA, inference allocation still scattered

---

## Proposed Architecture

### Layered Structure

```
┌─────────────────────────────────────────────────────────┐
│  Application Layer (selfdrive/*)                        │
│  - stereod, modeld, camerad, controlsd                  │
│  - Requests: "stereo_yolo", cameras, RGA preprocessing  │
└─────────────────────────────────────────────────────────┘
                           ↓
┌─────────────────────────────────────────────────────────┐
│  Common Inference Layer (common/inference/)             │
│  - InferenceManager (backend-agnostic)                  │
│  - ModelRegistry (loads from YAML)                      │
│  - Backend adapters (RKNN, AXCL, CPU)                   │
└─────────────────────────────────────────────────────────┘
                           ↓
┌─────────────────────────────────────────────────────────┐
│  Platform Configuration Layer (common/platform/rk3588/) │  ← NEW
│  - Inference allocation strategy (cores, devices)       │
│  - Performance policies (thermal, power, latency)       │
│  - Platform-specific optimizations                      │
└─────────────────────────────────────────────────────────┘
                           ↓
┌─────────────────────────────────────────────────────────┐
│  Hardware Acceleration Layer (common/hardware/rk3588/)  │
│  - NPU scheduler & pool (gpu_npu_pool.py)               │
│  - Camera HAL (V4L2, CSI, USB)                          │
│  - Accelerator HAL (RGA, MPP, DMA-BUF)                  │
└─────────────────────────────────────────────────────────┘
                           ↓
┌─────────────────────────────────────────────────────────┐
│  Hardware Abstraction Layer (system/hardware/)          │
│  - HardwareBase interface (base.py)                     │
│  - Hardware detection (RK3588, PC, etc.)                │
│  - Capabilities detection (NPU, cameras, PCIe)          │
└─────────────────────────────────────────────────────────┘
                           ↓
                    Linux Kernel
```

### Key Principles

1. **Hardware-agnostic model registry** - Same YAML works on all platforms
2. **Platform-specific allocation** - Each platform defines optimal resource allocation
3. **Clean separation** - Each layer has clear responsibilities
4. **Extensibility** - Adding RK3688 only requires new platform config + HAL implementation

---

## Detailed Layer Design

### Layer 1: Hardware Abstraction Layer (HAL)
**Location**: `system/hardware/`

**Purpose**: Detect hardware, provide base interface

**Structure**:
```
system/hardware/
├── __init__.py           # Auto-detect and expose HARDWARE singleton
├── base.py              # HardwareBase abstract class
├── base.h               # C++ interface
├── hw.py                # Paths management
├── capabilities.py      # Capability detection (NPU, cameras, PCIe)
├── power_monitoring.py  # Power/thermal monitoring
├── storage.py           # Storage management
└── tests/
```

**Key Pattern**:
```python
from openpilot.system.hardware import HARDWARE, RK3588, PC

# Auto-detected singleton
HARDWARE.initialize_hardware()
capabilities = HARDWARE.get_capabilities()
```

**Responsibilities**:
- Hardware detection (device tree, `/proc/cpuinfo`)
- Expose hardware capabilities (NPU count, camera types)
- Thermal/power monitoring APIs
- **NOT responsible for**: Inference allocation, camera configuration

---

### Layer 2: Hardware Acceleration Layer
**Location**: `common/hardware/<platform>/`

**Purpose**: Platform-specific hardware accelerators (NPU, GPU, RGA, cameras)

**Structure for RK3588**:
```
common/hardware/rk3588/
├── __init__.py           # Exports all RK3588-specific infrastructure
├── hardware.py           # RK3588Hardware class (implements HardwareBase)
├── hardware.h            # C++ RK3588 interface
│
├── camera/               # Camera HAL (NEW - consolidates V4L2 code)
│   ├── __init__.py      # Exports camera interfaces
│   ├── v4l2.py          # Unified V4L2 implementation (DMA-BUF, MMAP)
│   ├── csi.py           # CSI camera (OX03C10, IMX415)
│   ├── usb.py           # USB camera (UVC)
│   ├── exposure.py      # Auto-exposure controller
│   └── sensors/         # Sensor-specific drivers
│       ├── ox03c10.py
│       ├── imx415.py
│       └── os04c10.py
│
├── accel/               # Accelerator HAL (NEW - consolidates RGA/MPP/NPU)
│   ├── __init__.py      # Exports accelerator pools
│   ├── rga.py           # RGA pool (consolidate rga_pool + rga_interface)
│   ├── mpp.py           # MPP encoder pool
│   ├── npu.py           # NPU pool (from gpu_npu_pool.py)
│   ├── scheduler.py     # NPU scheduler (from npu_scheduler.py)
│   └── dmabuf.py        # DMA-BUF integration (from dmabuf_integration.py)
│
├── optimization.py      # System-level optimization (lubancat patterns)
├── monitoring.py        # Performance monitoring (from pool_monitoring.py)
├── capabilities.py      # RK3588-specific capability detection
├── README.md            # RK3588 hardware documentation
└── tests/               # Hardware layer tests
```

**Key Exports**:
```python
from openpilot.common.hardware.rk3588 import (
    # Camera interfaces
    RK3588Camera, CSICamera, USBCamera,

    # Accelerator pools
    RGAPool, MPPPool, NPUPool, NPUScheduler,

    # DMA-BUF management
    DMABufIntegration,

    # Quick setup
    quick_setup,
)
```

**Responsibilities**:
- Camera drivers and V4L2 abstraction
- Hardware accelerator pools (RGA, MPP, NPU)
- DMA-BUF zero-copy memory management
- NPU core scheduling (low-level)
- **NOT responsible for**: Which model goes on which core (that's platform config)

---

### Layer 3: Platform Configuration Layer (NEW)
**Location**: `common/platform/<platform>/`

**Purpose**: Platform-specific inference allocation, performance policies, optimizations

**Structure for RK3588**:
```
common/platform/rk3588/
├── __init__.py              # Exports platform configuration
├── inference_allocation.py  # Inference allocation strategy (NEW)
├── performance_policy.py    # Performance/power/thermal policies (NEW)
├── optimization_config.py   # Platform-specific optimizations
└── tests/
```

#### **inference_allocation.py** - The Key Innovation

This file defines **how models are allocated to hardware resources** on RK3588.

```python
"""RK3588 inference allocation strategy.

This module defines which models run on which NPU cores/devices
and configures memory allocation strategies for optimal performance.
"""

from dataclasses import dataclass
from typing import Dict, Optional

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
```

#### **performance_policy.py** - Thermal and Power Management

```python
"""RK3588 performance policies for thermal/power management."""

from dataclasses import dataclass
from enum import Enum


class PerformanceMode(Enum):
  """Performance modes for RK3588."""
  MAX_PERFORMANCE = "max_performance"     # All cores, max clocks, high power
  BALANCED = "balanced"                   # Default, balanced power/perf
  POWER_SAVE = "power_save"              # Reduce clocks, disable unused cores
  THERMAL_THROTTLE = "thermal_throttle"   # Emergency thermal protection


@dataclass
class PerformancePolicy:
  """Performance policy configuration."""
  mode: PerformanceMode
  max_npu_cores: int              # Limit NPU cores in use
  max_npu_freq_mhz: int           # NPU frequency limit
  max_gpu_freq_mhz: int           # GPU frequency limit
  thermal_threshold_c: float      # Temperature threshold for throttling


class RK3588PerformancePolicy:
  """Manages performance policies for RK3588."""

  POLICIES = {
    PerformanceMode.MAX_PERFORMANCE: PerformancePolicy(
      mode=PerformanceMode.MAX_PERFORMANCE,
      max_npu_cores=3,
      max_npu_freq_mhz=1000,
      max_gpu_freq_mhz=1000,
      thermal_threshold_c=85.0,
    ),

    PerformanceMode.BALANCED: PerformancePolicy(
      mode=PerformanceMode.BALANCED,
      max_npu_cores=3,
      max_npu_freq_mhz=800,
      max_gpu_freq_mhz=800,
      thermal_threshold_c=75.0,
    ),

    PerformanceMode.POWER_SAVE: PerformancePolicy(
      mode=PerformanceMode.POWER_SAVE,
      max_npu_cores=2,
      max_npu_freq_mhz=600,
      max_gpu_freq_mhz=600,
      thermal_threshold_c=70.0,
    ),
  }

  @classmethod
  def get_policy(cls, mode: PerformanceMode) -> PerformancePolicy:
    """Get performance policy for a mode."""
    return cls.POLICIES[mode]
```

**Responsibilities**:
- Define inference allocation strategy (cores, devices, memory)
- Performance/power/thermal policies
- Platform-specific optimizations
- **This is where we adapt to different hardware platforms**

---

### Multi-Accelerator Management (No Conflicts by Design)

The platform configuration layer ensures **zero conflicts** between accelerators by:

#### 1. **Dedicated Device Allocation**
Each daemon uses a dedicated accelerator device:
```python
# No contention - each model has exclusive device access
ALLOCATION_MAP = {
  "vision_model": device="main_npu",      # RK3588 NPU cores 0,1
  "policy_model": device="main_npu",      # RK3588 NPU core 2
  "stereo_yolo": device="main_npu",       # RK3588 NPU cores 0,1 (time-shared)
  "adjacent_yolo": device="pcie_axcl",    # AXCL PCIe (left/right lanes)
  "pointpillars": device="pcie_hailo",    # HAILO PCIe (lidar)
}
```

#### 2. **Backend-Specific Adapters**
Each backend has its own adapter with independent runtime:
```
common/inference/adapters/
├── rknn.py       # RKNN runtime (RKNNLite API)
├── axcl.py       # AXCL runtime (libax_sys.so)
├── hailo.py      # HAILO runtime (libhailort.so) - NEW
└── cpu.py        # CPU fallback (OpenCV/NumPy)
```

#### 3. **Resource Isolation**
- **Main NPU (RKNN)**: Time-shared cores (0,1,2) with priority scheduling
- **AXCL PCIe**: Dedicated device `/dev/ax650n`, independent runtime
- **HAILO PCIe**: Dedicated device `/dev/hailo0`, independent runtime
- **No shared memory** - each backend uses its own DMA buffers

#### 4. **Adding HAILO Backend Adapter**

**`common/inference/adapters/hailo.py`** (NEW):
```python
"""HAILO inference adapter for RK3588 platform."""

from pathlib import Path
from typing import Any, List

try:
  import hailo_platform as hailo
  HAILO_AVAILABLE = True
except ImportError:
  HAILO_AVAILABLE = False

from openpilot.common.inference.adapters.base import InferenceAdapter
from openpilot.common.inference.types import Backend, Detection, InferenceResult, ModelSpec


class HailoAdapter(InferenceAdapter):
  """HAILO HEF model inference adapter."""

  def __init__(self):
    if not HAILO_AVAILABLE:
      raise RuntimeError("hailo_platform not available")
    self.device = None
    self.network_group = None
    self.input_vstream = None
    self.output_vstream = None

  def load(self, spec: ModelSpec) -> bool:
    """Load HAILO HEF model."""
    if not spec.model_path.exists():
      raise FileNotFoundError(f"HAILO model not found: {spec.model_path}")

    # Initialize HAILO device
    devices = hailo.Device.scan()
    if not devices:
      raise RuntimeError("No HAILO devices found")

    self.device = hailo.Device(devices[0])

    # Load HEF (HAILO Executable Format)
    hef = hailo.HEF(str(spec.model_path))

    # Configure network group
    configure_params = self.device.create_configure_params(hef)
    self.network_group = self.device.configure(hef, configure_params)[0]

    # Create input/output virtual streams
    input_vstreams_params = hailo.InputVStreamParams.make_from_network_group(
      self.network_group, quantized=False, format_type=hailo.FormatType.UINT8
    )
    output_vstreams_params = hailo.OutputVStreamParams.make_from_network_group(
      self.network_group, quantized=False, format_type=hailo.FormatType.UINT8
    )

    self.input_vstream = hailo.InputVStreams(self.network_group, input_vstreams_params)
    self.output_vstream = hailo.OutputVStreams(self.network_group, output_vstreams_params)

    print(f"✅ HAILO model loaded: {spec.model_path.name}")
    return True

  def infer(self, inputs: Any) -> InferenceResult:
    """Run inference on HAILO."""
    import time
    start = time.perf_counter()

    # Send input to HAILO
    self.input_vstream.send(inputs)

    # Receive output from HAILO
    outputs = self.output_vstream.recv()

    processing_time = (time.perf_counter() - start) * 1000

    # Parse HAILO output (PointPillars/VoxelNet format)
    detections = self._parse_hailo_output(outputs)

    return InferenceResult(
      model_id=self.model_id,
      backend_used=Backend.HAILO,
      detections=detections,
      processing_time_ms=processing_time,
      raw_output=outputs,
    )

  def _parse_hailo_output(self, outputs: Any) -> List[Detection]:
    """Parse HAILO output to Detection format."""
    # TODO: Implement PointPillars/VoxelNet output parsing
    return []

  def release(self):
    """Release HAILO resources."""
    if self.network_group:
      self.network_group.release()
    if self.device:
      self.device.release()
```

**Update `common/inference/types.py`**:
```python
class Backend(Enum):
  """Available accelerator backends."""
  RKNN = "rknn"
  AXCL = "axcl"
  HAILO = "hailo"  # NEW
  CPU = "cpu"
```

**Update `common/inference/scheduler.py`**:
```python
def _get_adapter(self, backend: Backend) -> InferenceAdapter:
    """Get backend adapter."""
    if backend == Backend.RKNN:
        from openpilot.common.inference.adapters.rknn import RKNNAdapter
        return RKNNAdapter()
    elif backend == Backend.AXCL:
        from openpilot.common.inference.adapters.axcl import AXCLAdapter
        return AXCLAdapter()
    elif backend == Backend.HAILO:
        from openpilot.common.inference.adapters.hailo import HailoAdapter
        return HailoAdapter()
    elif backend == Backend.CPU:
        from openpilot.common.inference.adapters.cpu import CPUAdapter
        return CPUAdapter()
    else:
        raise ValueError(f"Unknown backend: {backend}")
```

#### 5. **Lidar Integration (Ethernet Connection)**

Lidar sensors connect via Ethernet (GMAC), not PCIe:
```
selfdrive/voxeld/
├── voxeld.py              # Lidar point cloud processing daemon
├── lidar_driver.py        # Ethernet UDP driver for Hesai/RoboSense
├── point_cloud.py         # Point cloud preprocessing
└── models/
    ├── pointpillars.hef   # HAILO HEF model
    └── voxelnet.hef       # HAILO HEF model
```

**Lidar Driver** (Ethernet UDP):
```python
# selfdrive/voxeld/lidar_driver.py
import socket

class HesaiDriver:
  """Hesai Pandar QT64 Ethernet driver."""
  def __init__(self, ip="192.168.1.201", port=2368):
    self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    self.sock.bind((ip, port))

  def read_packet(self):
    """Read UDP packet from lidar."""
    data, addr = self.sock.recvfrom(1248)  # Hesai packet size
    return self.parse_packet(data)

class RobosenseDriver:
  """RoboSense RS-M1 Ethernet driver."""
  def __init__(self, ip="192.168.1.200", port=6699):
    self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    self.sock.bind((ip, port))
```

**Key Point**: Lidar data comes via **Ethernet (GMAC)**, but inference runs on **HAILO PCIe** - no conflict because:
- Data acquisition: Ethernet UDP (network stack)
- Preprocessing: CPU (point cloud voxelization)
- Inference: HAILO PCIe (dedicated accelerator)

---

### Layer 4: Common Inference Layer
**Location**: `common/inference/`

**Purpose**: Backend-agnostic inference management

**Current Structure** (mostly good, minor changes):
```
common/inference/
├── __init__.py
├── types.py              # Backend, TaskType, ModelSpec, InferenceResult
├── registry.py           # ModelRegistry (loads YAML)
├── scheduler.py          # InferenceManager (orchestrates inference)
├── client.py             # Client interface for daemons
├── rga_service.py        # RGA preprocessing service
└── adapters/
    ├── base.py           # InferenceAdapter interface
    ├── rknn.py           # RKNN adapter
    ├── axcl.py           # AXCL adapter
    └── cpu.py            # CPU fallback adapter
```

**Key Changes**:
1. **InferenceManager applies platform allocation before loading**:
   ```python
   # In scheduler.py
   from openpilot.common.platform import get_platform_allocator

   class InferenceManager:
       def __init__(self, registry: ModelRegistry):
           self.registry = registry
           self.allocator = get_platform_allocator()  # RK3588InferenceAllocator

       def load_model(self, model_id: str):
           # Get ModelSpec from registry
           spec = self.registry.get(model_id)

           # Apply platform-specific allocation
           spec = self.allocator.apply_allocation(spec)

           # Load model with platform allocation
           adapter = self._get_adapter(spec.backend)
           return adapter.load(spec)
   ```

2. **Remove hardcoded cores from YAML** (or make them defaults):
   ```yaml
   models:
     - id: vision_model
       task: vision
       backend: rknn  # Generic backend
       path: selfdrive/modeld/models/driving_vision.rknn
       input_size: [512, 256]
       priority: 0
       # cores: removed (platform allocator decides)
   ```

**Responsibilities**:
- Load models from registry
- Apply platform allocation (via allocator)
- Manage backend adapters
- Schedule inference requests
- **Backend-agnostic** - works on any platform

---

### Layer 5: Application Layer
**Location**: `selfdrive/*/`

**Purpose**: Use inference, cameras, accelerators without knowing hardware details

**Key Pattern**:
```python
# In selfdrive/stereod/stereod.py
from openpilot.common.inference import InferenceManager
from openpilot.common.hardware.rk3588.camera import CSICamera

# Just request what you need, platform handles allocation
manager = InferenceManager(registry)
camera = CSICamera(device="/dev/video11")

# Inference automatically uses correct cores/device for this platform
result = manager.infer("stereo_yolo", frame)
```

**Responsibilities**:
- Request models by ID (not cores/devices)
- Process inference results
- Publish to cereal messaging
- **Hardware-agnostic** - same code on all platforms

---

## Migration Strategy

### Phase 1: Platform Configuration Layer (Weeks 1-2)

#### Step 1.1: Create platform config structure
```bash
mkdir -p common/platform/rk3588
touch common/platform/__init__.py
touch common/platform/rk3588/__init__.py
touch common/platform/rk3588/inference_allocation.py
touch common/platform/rk3588/performance_policy.py
```

#### Step 1.2: Implement RK3588InferenceAllocator
- Extract current allocation from `inference_registry.yaml`
- Codify as `ALLOCATION_MAP` in `inference_allocation.py`
- Add NPU budget comments and justification

#### Step 1.3: Integrate with InferenceManager
- Modify `common/inference/scheduler.py` to call allocator
- Add platform detection: auto-load RK3588InferenceAllocator on RK3588

#### Step 1.4: Test allocation override
- Verify models load with correct cores
- Verify backend selection works
- Test fallback strategies

**Validation**: All existing models work with new allocator, same NPU budget as before

---

### Phase 2: Camera HAL Consolidation (Weeks 2-3)

#### Step 2.1: Create camera HAL structure
```bash
mkdir -p common/hardware/rk3588/camera
mkdir -p common/hardware/rk3588/camera/sensors
```

#### Step 2.2: Consolidate V4L2 implementations
- Merge `selfdrive/camerad/v4l2.py` + `common/v4l2/v4l2_core.py`
- Create unified `common/hardware/rk3588/camera/v4l2.py`
- Support both DMA-BUF and MMAP modes
- Delete old implementations

#### Step 2.3: Create camera interfaces
- `csi.py` - CSI camera (OX03C10, IMX415)
- `usb.py` - USB camera (UVC)
- Move sensor drivers to `sensors/`

#### Step 2.4: Update daemons
- Modify `camerad.py`, `webcamd.py`, `leftd.py`, `rightd.py`
- Use new camera HAL imports
- Remove duplicate V4L2 code

**Validation**: All cameras work, zero-copy DMA-BUF still functional

---

### Phase 3: Accelerator HAL Consolidation (Weeks 3-4)

#### Step 3.1: Create accelerator HAL structure
```bash
mkdir -p common/hardware/rk3588/accel
```

#### Step 3.2: Consolidate RGA code
- Merge `common/rga_pool.py` + `common/rga_interface.py` + `common/hwaccel/rga/`
- Create unified `common/hardware/rk3588/accel/rga.py`
- Delete old implementations
- Update imports across codebase

#### Step 3.3: Move NPU/MPP pools
- Move `gpu_npu_pool.py` → `accel/npu.py`
- Move `npu_scheduler.py` → `accel/scheduler.py`
- Move `dmabuf_integration.py` → `accel/dmabuf.py`
- Move `mpp_pool.py` → `accel/mpp.py`
- Update imports

#### Step 3.4: Clean up exports
- Update `common/hardware/rk3588/__init__.py` with clean exports
- Update `system/hardware/__init__.py` if needed
- Remove deprecated `common/hwaccel/` if empty

**Validation**: RGA, NPU, MPP pools work, DMA-BUF zero-copy functional

---

### Phase 4: Documentation & Testing (Week 4)

#### Step 4.1: Update documentation
- Update `CLAUDE.md` with new HAL structure
- Update README files in each layer
- Document platform config pattern

#### Step 4.2: Add tests
- Test platform allocator with different hardware
- Test camera HAL with CSI/USB cameras
- Test accelerator pools
- Test fallback strategies

#### Step 4.3: Validate end-to-end
- Full system test on RK3588
- Verify NPU budget unchanged
- Verify performance unchanged
- Check for resource leaks

**Validation**: All tests pass, documentation complete, ready for RK3688 addition

---

## Adding New Platform (RK3688 Example)

With the new HAL structure, adding RK3688 support is straightforward:

### Step 1: Create hardware layer
```bash
mkdir -p common/hardware/rk3688
cp -r common/hardware/rk3588/* common/hardware/rk3688/
# Modify for RK3688 specifics (6 NPU cores, different device nodes, etc.)
```

### Step 2: Create platform config
```bash
mkdir -p common/platform/rk3688
```

**`common/platform/rk3688/inference_allocation.py`**:
```python
class RK3688InferenceAllocator:
  """Inference allocation for RK3688 (6 NPU cores, 12 TOPS)."""

  ALLOCATION_MAP: Dict[str, AllocationStrategy] = {
    "vision_model": AllocationStrategy(
      backend=Backend.RKNN,
      device="main_npu",
      cores="0,1,2",            # 3 cores for vision (6 TOPS)
      memory_strategy="dmabuf",
      priority=0,
    ),

    "policy_model": AllocationStrategy(
      backend=Backend.RKNN,
      device="main_npu",
      cores="3,4",              # 2 cores for policy (4 TOPS)
      memory_strategy="dmabuf",
      priority=0,
    ),

    "stereo_yolo": AllocationStrategy(
      backend=Backend.RKNN,
      device="main_npu",
      cores="5",                # 1 core for stereo YOLO (2 TOPS)
      memory_strategy="dmabuf",
      priority=1,
    ),

    # ... etc
  }
```

### Step 3: Update hardware detection
**`system/hardware/__init__.py`**:
```python
def _is_rk3688() -> bool:
    with open('/proc/device-tree/compatible') as f:
        return 'rk3688' in f.read()

if _is_rk3688():
    from openpilot.common.hardware.rk3688.hardware import RK3688Hardware
    HARDWARE = RK3688Hardware(detected=True)
elif _is_rk3588():
    from openpilot.common.hardware.rk3588.hardware import RK3588Hardware
    HARDWARE = RK3588Hardware(detected=RK3588_DETECTED)
else:
    HARDWARE = HardwareNone()
```

### Step 4: Platform allocator auto-detection
**`common/platform/__init__.py`**:
```python
from openpilot.system.hardware import RK3588, RK3688, PC

def get_platform_allocator():
    if RK3688:
        from openpilot.common.platform.rk3688 import RK3688InferenceAllocator
        return RK3688InferenceAllocator()
    elif RK3588:
        from openpilot.common.platform.rk3588 import RK3588InferenceAllocator
        return RK3588InferenceAllocator()
    else:
        # PC or unknown, use default allocator
        from openpilot.common.platform.default import DefaultInferenceAllocator
        return DefaultInferenceAllocator()
```

**That's it!** Application layer requires ZERO changes. Same model registry, same daemon code.

---

## Benefits

### 1. **Hardware-Agnostic Model Registry**
- Same `inference_registry.yaml` works on RK3588, RK3688, Qualcomm
- Platform allocator decides cores/devices at runtime
- Easy to test models on different hardware

### 2. **Platform-Specific Optimization**
- Each platform has optimal NPU budget allocation
- Easy to A/B test allocation strategies
- Thermal/power policies per platform

### 3. **Clean Separation of Concerns**
- **HAL**: Hardware capabilities (what exists)
- **Platform Config**: Allocation strategy (how to use it)
- **Inference**: Backend-agnostic execution (what to run)
- **Application**: Business logic (what it means)

### 4. **Easy to Extend**
- Adding RK3688: Copy RK3588 platform config, adjust cores
- Adding Qualcomm: Implement QualcommHardware + QualcommInferenceAllocator
- Testing new allocation: Modify platform config, no app changes

### 5. **Testability**
- Can mock platform allocator for testing
- Can switch allocation strategies at runtime
- Easy to validate NPU budget

---

## File Structure Summary

```
common/
├── hardware/              # Hardware Acceleration Layer
│   ├── rk3588/
│   │   ├── camera/       # Camera HAL (V4L2, CSI, USB)
│   │   ├── accel/        # Accelerators (RGA, NPU, MPP, DMA-BUF)
│   │   ├── hardware.py
│   │   └── ...
│   └── rk3688/           # Future platform
│
├── platform/             # Platform Configuration Layer (NEW)
│   ├── __init__.py       # Auto-detect platform, export allocator
│   ├── rk3588/
│   │   ├── inference_allocation.py  # NPU core allocation
│   │   ├── performance_policy.py    # Thermal/power policies
│   │   └── ...
│   └── rk3688/           # Future platform
│
└── inference/            # Common Inference Layer
    ├── scheduler.py      # InferenceManager (uses platform allocator)
    ├── registry.py
    └── adapters/

system/
└── hardware/             # Hardware Abstraction Layer (HAL)
    ├── __init__.py       # Hardware detection + HARDWARE singleton
    ├── base.py           # HardwareBase interface
    └── capabilities.py

selfdrive/                # Application Layer
├── modeld/
├── stereod/
├── camerad/
└── ...
```

---

## Open Questions

1. **Should platform config live in `common/platform/` or `common/hardware/<platform>/config/`?**
   - **Recommendation**: `common/platform/` - clearer separation

2. **Should we support runtime allocation switching (for thermal throttling)?**
   - **Recommendation**: Yes - PerformancePolicy can adjust cores at runtime

3. **How to handle hybrid allocation (model splits across main NPU + PCIe NPU)?**
   - **Recommendation**: Add `multi_device` flag to AllocationStrategy

4. **Should model registry YAML have default cores (overridden by platform)?**
   - **Recommendation**: Yes - registry has sensible defaults, platform can override

---

## Timeline

- **Week 1**: Platform configuration layer + allocator
- **Week 2**: Camera HAL consolidation
- **Week 3**: Accelerator HAL consolidation
- **Week 4**: Documentation, testing, validation

**Total**: 4 weeks for complete HAL reorganization

---

## Success Criteria

1. ✅ All existing functionality preserved (cameras, inference, accelerators)
2. ✅ Zero performance regression
3. ✅ NPU budget allocation unchanged (6.0 TOPS on RK3588)
4. ✅ Adding RK3688 requires <1 week of work
5. ✅ Application layer requires zero changes for new platforms
6. ✅ Clear documentation for each layer
7. ✅ All tests pass

---

## Conclusion

This HAL reorganization provides:
- **Clear layering** with distinct responsibilities
- **Platform-specific inference allocation** as a first-class concept
- **Consolidated camera and accelerator code** in hardware layer
- **Easy extensibility** for new hardware platforms

The key innovation is the **Platform Configuration Layer**, which sits between the generic inference manager and the hardware-specific acceleration layer, allowing the same application code to run optimally on different hardware platforms.
