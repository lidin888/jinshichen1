# EnhancedPilot HAL Layer — Best-in-Class Refactoring Plan

**Date**: 2025-12-07 (Updated after lubancat review)
**Status**: In Progress
**Approach**: Ruthless minimalism matching lubancat examples
**Primary Reference**: **lubancat examples** (rknn_model_zoo, lubancat_ai_manual_code)
**Secondary Reference**: openpilot upstream patterns

---

## Design Philosophy

### Lubancat Reality Check

**CRITICAL FINDING**: After reviewing actual lubancat examples:

| Component | Lubancat Pattern | Lines | Our Target |
|-----------|------------------|-------|------------|
| **NPU Runtime** | Inline `RKNNLite()` calls | 15 lines | ~40 line class wrapper |
| **Image Resize** | `cv2.resize()` everywhere | 1 line | cv2-only (no RGA bindings) |
| **Platform Detect** | Inline `/proc/device-tree/compatible` | 10 lines | 15 line function |
| **Postprocessing** | Inline NumPy in same file | 100 lines | Keep separate (reused) |

**Key Insight**: Lubancat uses **zero abstraction**. A complete YOLOv5 inference script is ~200 lines including postprocessing.

### Design Principles

| Principle | Implementation | Lubancat Evidence |
|-----------|----------------|-------------------|
| **Ruthless minimalism** | Only wrap what's reused across 3+ daemons | resnet18 example: 50 lines total |
| **Direct SDK calls** | `RKNNLite()` → `load_rknn()` → `inference()` | No wrappers in examples |
| **cv2 for preprocessing** | Use `cv2.resize()`, not librga bindings | All examples use cv2, librga unused |
| **Fail fast** | Check `ret != 0`, raise immediately | `if ret != 0: exit(ret)` |
| **Platform detection** | Read `/proc/device-tree/compatible` inline | 10 line `get_host()` function |
| **Shared code only** | Keep in `common/` only if used by 3+ daemons | NPU, allocation used by 4+ daemons |

---

## Reference Architecture Analysis

### 1. openpilot Pattern: Device HAL vs Accelerators

**Device HAL** (`system/hardware/`):
```python
# system/hardware/__init__.py
TICI = os.path.isfile('/TICI')
HARDWARE = Tici() if TICI else Pc()
```

**Accelerators** (embedded in daemons):
```python
# selfdrive/modeld/modeld.py - NO separate abstraction layer!
from tinygrad.tensor import Tensor
# Direct tinygrad usage in modeld, no "common/hardware/gpu/" layer
```

**Key insight**: openpilot has NO `system/hardware/tici/npu.py` or `common/hardware/snpe/`. Accelerator code lives in the daemon that uses it.

**Our difference**: We share NPU across 4+ daemons (modeld, stereod, leftd, rightd), so `common/hardware/rk3588/npu.py` makes sense.

### 2. Lubancat Pattern: Inline Everything

```python
# ~/lubancat/.../yolov5_inference/test.py (complete script ~200 lines)
from rknnlite.api import RKNNLite
import cv2

rknn = RKNNLite()
ret = rknn.load_rknn('yolov5s_for_rk3588.rknn')
if ret != 0:
    print('Load failed')
    exit(ret)

ret = rknn.init_runtime()
if ret != 0:
    exit(ret)

img = cv2.imread('bus.jpg')
img = cv2.resize(img, (640, 640))  # ← cv2, NOT RGA!
outputs = rknn.inference(inputs=[img])
# ... postprocessing inline ...
rknn.release()
```

**Key insights**:
- **No RGA from Python** - all examples use `cv2.resize()`
- **No wrapper classes** - direct `RKNNLite()` instantiation
- **Platform detection inline** - 10 line function in same file
- **Total abstraction layers**: 0

### 3. Lubancat RGA Reality

**Finding**: After searching all lubancat Python examples - **ZERO usage of librga from Python**.

- Image preprocessing: `cv2.resize()`
- Format conversion: `cv2.cvtColor()`
- Letterbox padding: NumPy array operations

**Conclusion**: Building Python RGA bindings is **NOT** best-in-class. It's over-engineering.

---

## Corrected Directory Structure

**Architecture Decision**: Keep accelerators in `common/` because they're shared across multiple daemons (modeld, stereod, leftd, rightd). This differs from openpilot because they use tinygrad only in modeld.

```
system/hardware/                    # DEVICE HAL ONLY (openpilot pattern)
├── __init__.py                     # Exports HARDWARE singleton
├── base.py                         # HardwareBase ABC (upstream)
├── rk3588.py                       # RK3588Hardware - thermal, power, reboot
└── pc.py                           # PC fallback

common/hardware/                    # SHARED ACCELERATORS (multi-daemon)
├── __init__.py                     # Exports Backend, AllocationStrategy
├── allocation.py                   # Model → backend/core mapping (KEEP)
├── rk3588/                         # RK3588 shared infrastructure
│   ├── __init__.py                 # Exports npu, rga modules
│   ├── npu.py                      # RKNN runtime (minimal wrapper)
│   ├── rga.py                      # cv2-based resize (NO native bindings)
│   ├── gps.py                      # GPS/RTK UART interface
│   ├── gpio.py                     # GPIO control (KEEP as-is)
│   ├── core.py                     # CPU affinity (KEEP as-is)
│   ├── config.py                   # Platform detection (KEEP as-is)
│   └── camera/                     # Camera interfaces (KEEP as-is)
└── pcie/                           # PCIe accelerators
    ├── axcl.py                     # AX650N (KEEP)
    └── hailo.py                    # Hailo M8 (KEEP)
```

### What Changes (Corrected)

| Current | New | Reason |
|---------|-----|--------|
| `common/hardware/rk3588/rknn.py` | `npu.py` (rename only) | Clearer name, stays in common/ |
| `common/hardware/rk3588/accel.py` | Deprecation shim | Backward compat exports |
| `common/hardware/rk3588/rga.py` | cv2-only (drop native bindings plan) | Lubancat uses cv2, not librga |
| `common/hardware/rk3588/gps.py` | Expand UART7/UART2 | ✅ Already done |
| `common/hardware/rk3588/pool.py` | **DELETE** | 3220 lines dead code |
| `common/hardware/rk3588/inference/` | **DELETE** | Over-abstraction |
| `common/hardware/base.py` | **DELETE** | Unused duplicate |
| `system/hardware/rk3588.py` | **STAY IN COMMON** | Device HAL not needed yet

---

## Component Designs (Lubancat-Aligned)

### 1. NPU Runtime (`common/hardware/rk3588/npu.py`)

**Status**: ✅ Current implementation acceptable, simplify slightly

**Lubancat comparison**:
- Lubancat: 15 lines inline
- Our current: ~200 lines with logging, error handling, context managers
- Our target: ~60 lines (minimal wrapper for reuse)

**Simplification needed**:
```python
"""Minimal RKNN wrapper matching lubancat pattern."""
from rknnlite.api import RKNNLite

CORE_MASK_MAP = {
    "0": 1, "1": 2, "2": 4,
    "0,1": 3, "0,2": 5, "1,2": 6,
    "0,1,2": 7, "all": 7
}

class RKNNRuntime:
    """Minimal RKNNLite wrapper - matches lubancat resnet18 pattern."""

    def __init__(self, model_path: str, cores: str = "0,1"):
        self.rknn = RKNNLite()

        ret = self.rknn.load_rknn(model_path)
        if ret != 0:
            raise RuntimeError(f"load_rknn failed: {ret}")

        core_mask = CORE_MASK_MAP.get(cores, 7)
        ret = self.rknn.init_runtime(core_mask=core_mask)
        if ret != 0:
            raise RuntimeError(f"init_runtime failed: {ret}")

    def infer(self, inputs):
        """Run inference."""
        if not isinstance(inputs, list):
            inputs = [inputs]
        return self.rknn.inference(inputs=inputs)

    def release(self):
        self.rknn.release()
```

**Target**: ~40 lines (vs current 200, vs lubancat inline 15)

**Action**: Simplify current `npu.py` to remove:
- Extensive logging
- Platform detection (move to config.py)
- Complex error recovery
- Unused helper methods

---

### 2. RGA Resize (`common/hardware/rk3588/rga.py`)

**Pattern**: Native C++ with Python bindings, cv2 fallback

```python
"""RK3588 RGA Hardware Resize — Direct im2d API.

Uses native librga bindings when available, falls back to cv2.resize.
No session management, no handles — just resize.
"""

import numpy as np

# Try native bindings first
try:
    from . import _rga_native  # pybind11 module
    HW_AVAILABLE = True
except ImportError:
    HW_AVAILABLE = False

def resize(src: np.ndarray, width: int, height: int) -> np.ndarray:
    """Resize image using RGA hardware or cv2 fallback."""
    if HW_AVAILABLE:
        return _rga_native.imresize(src, width, height)

    import cv2
    return cv2.resize(src, (width, height), interpolation=cv2.INTER_LINEAR)

def resize_letterbox(src: np.ndarray, width: int, height: int, pad_color=(0,0,0)) -> tuple:
    """Resize with letterbox padding for YOLO. Returns (resized, ratio, (dw, dh))."""
    h, w = src.shape[:2]
    ratio = min(width / w, height / h)
    new_w, new_h = int(w * ratio), int(h * ratio)

    resized = resize(src, new_w, new_h)

    dw, dh = (width - new_w) // 2, (height - new_h) // 2
    padded = np.full((height, width, 3), pad_color, dtype=np.uint8)
    padded[dh:dh+new_h, dw:dw+new_w] = resized

    return padded, ratio, (dw, dh)
```

**Native bindings** (`_rga_native.cpp` — to be implemented):

```cpp
// common/hardware/rk3588/native/rga_bindings.cpp
#include <pybind11/pybind11.h>
#include <pybind11/numpy.h>
#include "im2d.hpp"

namespace py = pybind11;

py::array_t<uint8_t> imresize(py::array_t<uint8_t> src, int dst_w, int dst_h) {
    auto buf = src.request();
    int src_w = buf.shape[1];
    int src_h = buf.shape[0];

    auto dst = py::array_t<uint8_t>({dst_h, dst_w, 3});
    auto dst_buf = dst.request();

    rga_buffer_t src_rga = wrapbuffer_virtualaddr(
        buf.ptr, src_w, src_h, RK_FORMAT_BGR_888);
    rga_buffer_t dst_rga = wrapbuffer_virtualaddr(
        dst_buf.ptr, dst_w, dst_h, RK_FORMAT_BGR_888);

    IM_STATUS status = imresize(src_rga, dst_rga);
    if (status != IM_STATUS_SUCCESS) {
        throw std::runtime_error("RGA resize failed");
    }

    return dst;
}

PYBIND11_MODULE(_rga_native, m) {
    m.def("imresize", &imresize, "RGA hardware resize");
}
```

---

### 3. GPS/RTK Module (`common/hardware/rk3588/gps.py`)

**Your configuration**: UART7 for GPS inquiry, UART2 for RTK correction

```python
"""RK3588 GPS/RTK Interface — UART7 (GPS) + UART2 (RTK).

Hardware configuration:
- /dev/ttyS7 (UART7): GPS receiver query (NMEA/UBX)
- /dev/ttyS2 (UART2): NTRIP RTK correction input

Follows lubancat serial pattern: direct pyserial, no abstraction.
"""

import serial
from pathlib import Path
from dataclasses import dataclass
from typing import Optional

@dataclass
class GPSConfig:
    """GPS hardware configuration for RK3588."""
    gps_port: str = "/dev/ttyS7"      # UART7 - GPS receiver
    rtk_port: str = "/dev/ttyS2"      # UART2 - RTK corrections
    gps_baud: int = 115200
    rtk_baud: int = 115200

def is_gps_available(config: GPSConfig = GPSConfig()) -> bool:
    """Check if GPS hardware is present."""
    return Path(config.gps_port).exists()

def is_rtk_available(config: GPSConfig = GPSConfig()) -> bool:
    """Check if RTK correction port is present."""
    return Path(config.rtk_port).exists()

class GPSReader:
    """Direct GPS serial reader."""

    def __init__(self, config: GPSConfig = GPSConfig()):
        self.config = config
        self._ser: Optional[serial.Serial] = None

    def open(self):
        self._ser = serial.Serial(
            self.config.gps_port,
            self.config.gps_baud,
            timeout=1.0
        )

    def read_nmea(self) -> Optional[str]:
        """Read one NMEA sentence."""
        if not self._ser:
            return None
        line = self._ser.readline().decode('ascii', errors='ignore').strip()
        return line if line.startswith('$') else None

    def close(self):
        if self._ser:
            self._ser.close()
            self._ser = None

class RTKWriter:
    """Direct RTK correction writer."""

    def __init__(self, config: GPSConfig = GPSConfig()):
        self.config = config
        self._ser: Optional[serial.Serial] = None

    def open(self):
        self._ser = serial.Serial(
            self.config.rtk_port,
            self.config.rtk_baud,
            timeout=1.0
        )

    def write_rtcm(self, data: bytes) -> int:
        """Write RTCM3 correction data. Returns bytes written."""
        if not self._ser:
            return 0
        return self._ser.write(data)

    def close(self):
        if self._ser:
            self._ser.close()
            self._ser = None
```

---

### 4. GPIO Module (`common/hardware/rk3588/gpio.py`)

**Keep existing**, but add RK3588-specific pin definitions:

```python
"""RK3588 GPIO Control — sysfs and gpiochip interface.

Pin mapping for EnhancedPilot hardware:
- GPIO4_A3: Power LED
- GPIO3_C6: Status indicator
- etc. (add your pin mapping)

Follows lubancat GPIO pattern: direct sysfs, no HAL.
"""

# ... existing code ...

# Add EnhancedPilot-specific pin definitions
class Pins:
    """RK3588 GPIO pin assignments for EnhancedPilot."""
    POWER_LED = 131      # GPIO4_A3 = 4*32 + 0*8 + 3 = 131
    STATUS_LED = 118     # GPIO3_C6 = 3*32 + 2*8 + 6 = 118
    PANDA_RESET = 0      # TODO: Add your pin
    # Add more as needed
```

---

### 5. Device HAL (`system/hardware/rk3588.py`)

**Move from common/**, follows openpilot HardwareBase:

```python
"""RK3588 Device Hardware Implementation.

Implements HardwareBase for RK3588 platforms (Orange Pi 5, LubanCat, etc.)
Includes device-level operations: reboot, thermal, power, network.
Does NOT include accelerators (those are in common/hardware/rk3588/).
"""

from openpilot.system.hardware.base import HardwareBase, ThermalConfig, ThermalZone

class RK3588Hardware(HardwareBase):
    """RK3588 device HAL."""

    def __init__(self):
        self.variant = self._detect_variant()

    def _detect_variant(self) -> str:
        """Detect RK3588 board variant from device tree."""
        try:
            with open('/proc/device-tree/model') as f:
                return f.read().strip('\x00')
        except:
            return "RK3588"

    def get_device_type(self) -> str:
        return "rk3588"

    def get_thermal_config(self) -> ThermalConfig:
        return ThermalConfig(
            cpu=[
                ThermalZone(name="soc-thermal"),
                ThermalZone(name="bigcore0-thermal"),
                ThermalZone(name="bigcore1-thermal"),
            ],
            gpu=[ThermalZone(name="gpu-thermal")],
        )

    # ... implement other HardwareBase methods ...
```

---

## Files to Delete (Dead Code)

| File | Lines | Reason |
|------|-------|--------|
| `common/hardware/rk3588/pool.py` | 3,220 | Over-engineered pooling, never used |
| `common/hardware/rk3588/tests/test_pool_infrastructure.py` | ~200 | Tests dead code |
| `common/hardware/rk3588/inference/` | ~400 | Over-abstraction, merge useful parts into npu.py |
| `common/hardware/base.py` | 96 | Duplicates system/hardware/base.py |

**Total dead code removed**: ~4,000 lines

---

## Implementation Order

### Phase 1: Critical Path (4-6 hours)

1. **Create `common/hardware/rk3588/rga.py`** — Fix 13 broken imports
2. **Delete `pool.py`** — Remove 3,220 dead lines
3. **Rename `rknn.py` → `npu.py`** — Clear naming
4. **Update imports** in all consumers

### Phase 2: Cleanup (2-3 hours)

5. **Move `hardware.py` → `system/hardware/rk3588.py`**
6. **Delete `common/hardware/rk3588/inference/`** directory
7. **Delete `common/hardware/base.py`**
8. **Expand `gps.py`** with UART7/UART2 config

### Phase 3: Native Bindings (4-8 hours, optional)

9. **Build RGA pybind11 module** — Hardware resize
10. **Benchmark** — cv2 vs native RGA

---

## Verification Commands

```bash
# After Phase 1
python3 -c "from openpilot.common.hardware.rk3588 import rga; print(rga.resize.__doc__)"
python3 -c "from openpilot.common.hardware.rk3588 import npu; print('NPU OK')"
test ! -f common/hardware/rk3588/pool.py && echo "pool.py deleted"

# After Phase 2
python3 -c "from openpilot.system.hardware import HARDWARE; print(HARDWARE.get_device_type())"
test ! -d common/hardware/rk3588/inference && echo "inference/ deleted"

# Full test
pytest common/hardware/tests/ -v
pytest system/hardware/tests/ -v
```

---

## Why This is Best-in-Class

| Aspect | Current State | Proposed State | Industry Standard |
|--------|---------------|----------------|-------------------|
| **NPU runtime** | 308 lines + 3220 dead | ~50 lines | rknn-toolkit2: ~50 lines |
| **RGA resize** | Missing, broken imports | ~30 lines + native | librga: direct calls |
| **Device HAL** | Mixed in common/ | system/hardware/ | openpilot: system/hardware/ |
| **GPS/RTK** | 9-line stub | Full UART7/UART2 | Direct serial |
| **Dead code** | 4,000+ lines | 0 lines | N/A |
| **Abstraction layers** | 3+ | 0 | Rockchip: 0 |

---

## Summary

This refactoring:

1. **Eliminates 4,000+ lines of dead/over-engineered code**
2. **Aligns with upstream openpilot** (HardwareBase in system/)
3. **Aligns with Rockchip official SDKs** (direct calls, no abstraction)
4. **Adds GPS/RTK support** for your UART7/UART2 configuration
5. **Provides clear module boundaries** (device HAL vs accelerators)
6. **Is immediately actionable** — no design paralysis

The result is code that looks like it came from Rockchip's own examples, with openpilot's proven device abstraction pattern.
