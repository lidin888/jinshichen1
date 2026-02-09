# Consumer Impact Analysis — HAL Refactoring

**Scope**: `~/enhancedopenpilot/openpilot/selfdrive/` components
**Date**: 2025-12-07

---

## Summary

| Import Category | Files Affected | Breaking Change? | Migration Effort |
|-----------------|----------------|------------------|------------------|
| `RGABackend` from `accel.py` | **9 files** | 🔴 YES (missing class) | Medium |
| `SessionHandle, AccelerationTask` from `base.py` | **9 files** | 🟡 Path change | Low |
| `parse_core_mask` from `rknn.py` | **1 file** | 🟡 Rename to `npu.py` | Low |
| Camera modules from `camera/` | **6 files** | 🟢 No change | None |
| `HARDWARE` from `system.hardware` | **10 files** | 🟢 No change | None |
| `Paths` from `hw.py` | **5 files** | 🟢 No change | None |

---

## 🎬 Your Vision Pipeline: stereod → leftd/rightd

Your EnhancedOpenPilot has a stereo + blind-spot vision pipeline:

```mermaid
graph LR
    subgraph "Stereo Pipeline (stereod)"
        L[Left CSI Camera] --> |V4L2| StereoD
        R[Right CSI Camera] --> |V4L2| StereoD
        StereoD --> |Rectify| Disparity
        StereoD --> |RKNN| YOLO[YOLO Detection]
        Disparity --> Depth[XYZ Point Cloud]
    end

    subgraph "Blind-Spot Pipeline"
        USB2[Left USB Cam] --> |V4L2/OpenCV| LeftD
        USB3[Right USB Cam] --> |V4L2/OpenCV| RightD
        LeftD --> |AXCL| DepthL[Depth Estimation]
        LeftD --> |RKNN| YOLOL[YOLO Detection]
        RightD --> |AXCL| DepthR[Depth Estimation]
        RightD --> |RKNN| YOLOR[YOLO Detection]
    end

    subgraph "RGA Usage (Currently Broken)"
        StereoD -.-> |RGABackend| RGA[RGA Resize]
        LeftD -.-> |RGABackend| RGA
        RightD -.-> |RGABackend| RGA
    end
```

### Current RGA Usage Pattern in Your Pipeline

All three daemons use the **same broken pattern**:

```python
# stereod.py:241-243
self._rga_backend: RGABackend | None = None
self._rga_handle: SessionHandle | None = None
self._rga_resize_task = AccelerationTask(name="stereo_rga_resize", priority=5)

# stereod.py:341-347
def _ensure_rga_handle(self) -> None:
    if self._rga_backend is None:
        self._rga_backend = RGABackend()  # ❌ Class doesn't exist!
    if self._rga_handle is None:
        self._rga_handle = self._rga_backend.open(...)
```

**Impact**: stereod, leftd, rightd **cannot start** because `RGABackend` import fails.



## Detailed Impact by Component

### 🔴 CRITICAL: Files Importing `RGABackend` (Currently Broken!)

These files **already fail to import** because `RGABackend` class doesn't exist:

| File | Line | Import Statement |
|------|------|------------------|
| `stereod/stereod.py` | 33 | `from openpilot.common.hardware.rk3588.accel import RGABackend` |
| `leftd/leftd.py` | 29 | `from openpilot.common.hardware.rk3588.accel import RGABackend` |
| `rightd/rightd.py` | 28 | `from openpilot.common.hardware.rk3588.accel import RGABackend` |
| `modeld/modeld.py` | 24 | `from openpilot.common.hardware.rk3588.accel import RGABackend` |
| `camerad/camera.py` | 24 | `from openpilot.common.hardware.rk3588.accel import RGABackend` |
| `camerad/camerad_migrated.py` | 24 | `from openpilot.common.hardware.rk3588.accel import RGABackend` |
| `webcamd/webcamd_migrated.py` | 25 | `from openpilot.common.hardware.rk3588.accel import RGABackend` |
| `plated/rga.py` | 12 | `from openpilot.common.hardware.rk3588.accel import RGABackend` |
| `loopd/loopd.py` | 15 | `from openpilot.common.hardware.rk3588.accel import MPPEncoderBackend` |

**Migration**: After refactor, change to:
```python
# OLD (broken)
from openpilot.common.hardware.rk3588.accel import RGABackend

# NEW (proposed)
from openpilot.common.hardware.rk3588 import rga
# Then use: rga.resize(image, width, height)
```

---

### 🟡 MEDIUM: Files Importing from `common/hardware/base.py`

These files import `SessionHandle` and `AccelerationTask` which we're deleting:

| File | Import Statement |
|------|------------------|
| `stereod/stereod.py` | `from openpilot.common.hardware.base import SessionHandle, AccelerationTask` |
| `loopd/loopd.py` | `from openpilot.common.hardware.base import SessionHandle, MppNotAvailable` |
| `leftd/leftd.py` | `from openpilot.common.hardware.base import SessionHandle, AccelerationTask` |
| `webcamd/webcamd_migrated.py` | `from openpilot.common.hardware.base import SessionHandle, AccelerationTask` |
| `plated/rga.py` | `from openpilot.common.hardware.base import SessionHandle, AccelerationTask` |
| `camerad/camera.py` | `from openpilot.common.hardware.base import SessionHandle, AccelerationTask` |
| `camerad/camerad_migrated.py` | `from openpilot.common.hardware.base import SessionHandle, AccelerationTask` |
| `rightd/rightd.py` | `from openpilot.common.hardware.base import SessionHandle, AccelerationTask` |
| `modeld/modeld.py` | `from openpilot.common.hardware.base import SessionHandle, AccelerationTask` |

**Migration**: These abstractions are **not needed** with the new direct-call pattern:
```python
# OLD (over-abstracted)
from openpilot.common.hardware.base import SessionHandle, AccelerationTask
backend = RGABackend()
handle = backend.open(width, height, stream_type)
result = backend.process(task, handle)
backend.close(handle)

# NEW (direct, simple)
from openpilot.common.hardware.rk3588 import rga
result = rga.resize(image, width, height)  # That's it!
```

---

### 🟡 MEDIUM: Files Importing `parse_core_mask` from `rknn.py`

| File | Line | Import Statement |
|------|------|------------------|
| `modeld/vision/yolo_rknn.py` | 26 | `from openpilot.common.hardware.rk3588.rknn import parse_core_mask` |

**Migration**: After rename to `npu.py`:
```python
# OLD
from openpilot.common.hardware.rk3588.rknn import parse_core_mask

# NEW
from openpilot.common.hardware.rk3588.npu import parse_core_mask
```

---

### 🟢 NO CHANGE: Camera Module Imports

These are stable, no changes needed:

| File | Import |
|------|--------|
| `leftd/leftd.py` | `from openpilot.common.hardware.rk3588.camera.usb import USBCamera` |
| `leftd/leftd.py` | `from openpilot.common.hardware.rk3588.camera.exposure import ExposureController` |
| `rightd/rightd.py` | `from openpilot.common.hardware.rk3588.camera.usb import USBCamera` |
| `rightd/rightd.py` | `from openpilot.common.hardware.rk3588.camera.exposure import ExposureController` |
| `webcamd/webcamd.py` | `from openpilot.common.hardware.rk3588.camera.v4l2 import ...` |
| `webcamd/webcamd.py` | `from openpilot.common.hardware.rk3588.camera.usb import USBCamera` |
| `camerad/camera.py` | `from openpilot.common.hardware.rk3588.camera.exposure import ExposureController` |
| `camerad/camerad_migrated.py` | `from openpilot.common.hardware.rk3588.camera import OX03C10Camera, ...` |

---

### 🟢 NO CHANGE: System Hardware Imports

These are stable, following upstream openpilot pattern:

| File | Import |
|------|--------|
| `stereod/stereod.py` | `from openpilot.system.hardware import HARDWARE` |
| `lined/lined.py` | `from openpilot.system.hardware import BIG_CORES` |
| `locationd/calibrationd.py` | `from openpilot.system.hardware import HARDWARE` |
| `selfdrived/selfdrived.py` | `from openpilot.system.hardware import HARDWARE` |
| `camerad/camerad.py` | `from openpilot.system.hardware import HARDWARE` |
| `sensord/sensord.py` | `from openpilot.system.hardware import HARDWARE` |
| `socketd/socketd.py` | `from openpilot.system.hardware import HARDWARE` |
| `modeld/modeld.py` | `from openpilot.system.hardware import RK3588` |
| `loopd/loopd.py` | `from openpilot.system.hardware.hw import Paths` |
| `snapd/snapd.py` | `from openpilot.system.hardware.hw import Paths` |
| `crashd/crashd.py` | `from openpilot.system.hardware.hw import Paths` |

---

## Migration Script

Here's the sed commands to update all imports after refactoring:

```bash
#!/bin/bash
# Run from ~/enhancedopenpilot/openpilot/selfdrive/

# 1. Replace RGABackend pattern (manual review needed for usage changes)
find . -name "*.py" -exec grep -l "RGABackend" {} \; | while read f; do
  echo "REVIEW NEEDED: $f (RGABackend usage)"
done

# 2. Replace rknn.py -> npu.py imports
sed -i 's/from openpilot.common.hardware.rk3588.rknn import/from openpilot.common.hardware.rk3588.npu import/g' \
  modeld/vision/yolo_rknn.py

# 3. Remove SessionHandle/AccelerationTask imports (requires code rewrite)
find . -name "*.py" -exec grep -l "SessionHandle\|AccelerationTask" {} \; | while read f; do
  echo "REFACTOR NEEDED: $f (remove session/task pattern)"
done
```

---

## Before/After Code Examples

### stereod.py (Before)

```python
from openpilot.common.hardware.base import SessionHandle, AccelerationTask
from openpilot.common.hardware.rk3588.accel import RGABackend

class StereoProcessor:
    def __init__(self):
        self._rga_backend = RGABackend()
        self._rga_handle = self._rga_backend.open(width, height, stream_type)
        self._rga_task = AccelerationTask(name="stereo_resize", priority=5)

    def process(self, frame):
        return self._rga_backend.process(self._rga_task, self._rga_handle, frame=frame, target_size=(640, 640))

    def close(self):
        self._rga_backend.close(self._rga_handle)
```

### stereod.py (After)

```python
from openpilot.common.hardware.rk3588 import rga

class StereoProcessor:
    def process(self, frame):
        return rga.resize(frame, 640, 640)

    # No close() needed — stateless!
```

**Lines of code**: 15 → 4 (73% reduction)

---

## Impact Summary

| Metric | Count |
|--------|-------|
| Total files to update | **18** |
| Currently broken (won't start) | **9** |
| Path-only changes (low effort) | **1** |
| Pattern removal (medium effort) | **9** |
| No changes needed | **11** |

### Recommended Order

1. **Create `rga.py`** — Unblocks 9 broken daemons
2. **Rename `rknn.py` → `npu.py`** — 1 file update
3. **Refactor session/task pattern** — 9 files, can be done incrementally
4. **Delete `common/hardware/base.py`** — After all consumers updated
