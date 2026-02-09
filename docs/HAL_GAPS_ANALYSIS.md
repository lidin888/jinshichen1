# HAL Refactoring Gaps Analysis

**Date**: 2025-12-07
**Comparison**: Current implementation vs lubancat best practices

---

## Executive Summary

✅ **Good news**: Core structure is correct, lubancat-aligned
⚠️ **Needs work**: Simplification pass to reduce line counts
❌ **Blockers**: Dead code still present (inference/)

**Overall Grade**: B+ (would be A after cleanup tasks)

---

## Detailed Gap Analysis

### 1. NPU Runtime (`npu.py`)

| Metric | Lubancat | Target | Current | Gap |
|--------|----------|--------|---------|-----|
| **Lines of code** | 15 (inline) | 60 | 299 | 🔴 5x too large |
| **Classes** | 1 simple | 1 | 1 + helpers | 🟡 Extra helpers |
| **Logging** | None | Errors only | Extensive | 🟡 Too verbose |
| **Error recovery** | `exit(ret)` | Raise | Try/except chains | 🟡 Over-complex |

**What's excessive**:
```python
# Current npu.py has:
- Platform detection (should use config.py)
- Extensive debug logging
- Multiple parse_core_mask implementations
- Unused helper methods
```

**Recommended simplification**:
```python
# Target ~60 lines:
from rknnlite.api import RKNNLite

CORE_MASK_MAP = {"0": 1, "1": 2, "2": 4, "0,1": 3, "0,1,2": 7, "all": 7}

class RKNNRuntime:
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
        if not isinstance(inputs, list):
            inputs = [inputs]
        return self.rknn.inference(inputs=inputs)

    def release(self):
        self.rknn.release()
```

**Action**: Remove 239 lines (299 → 60)

---

### 2. RGA Module (`rga.py`)

| Metric | Lubancat | Target | Current | Gap |
|--------|----------|--------|---------|-----|
| **Lines of code** | 1 (`cv2.resize`) | 100 | 221 | 🟡 2x target |
| **Functions** | N/A (inline) | 4-5 | Many variants | 🟡 Some unused |
| **Native bindings** | None | Optional | Planned | ✅ Good (perf) |

**Current variants**:
```python
resize()                  # ✅ Keep
resize_for_yolo()         # ✅ Keep
resize_for_depth()        # ✅ Keep
crop_and_resize()         # ✅ Keep
is_hardware_available()   # ✅ Keep
# ... others may be unused
```

**Action**: Audit which resize variants are actually used, remove dead functions

---

### 3. GPS Module (`gps.py`)

| Metric | Lubancat | Current | Status |
|--------|----------|---------|--------|
| **Lines** | N/A | 220 | ✅ Appropriate for dual UART |
| **Pattern** | pyserial direct | pyserial direct | ✅ Matches |
| **Abstraction** | None | Minimal classes | ✅ Acceptable |

**Verdict**: ✅ No changes needed - 220 lines is reasonable for UART7 + UART2 with NMEA/RTCM parsing

---

### 4. Dead Code Status

| File | Lines | Status | Action |
|------|-------|--------|--------|
| `pool.py` | 3,220 | ✅ **DELETED** | None needed |
| `inference/` | ~400 | ❌ **STILL PRESENT** | `git rm -r` |
| `tests/test_pool_infrastructure.py` | ~200 | ❌ **STILL PRESENT** | `git rm` |

**Remaining dead code**: ~600 lines

**Commands**:
```bash
cd /home/vcar/enhancedopenpilot
git rm -r common/hardware/rk3588/inference/
git rm common/hardware/rk3588/tests/test_pool_infrastructure.py 2>/dev/null || true
```

---

### 5. Abstraction Layers

**Lubancat**: 0 abstraction layers
**Current**: Minimal abstraction (only for code reuse)

| Layer | Justified? | Reason |
|-------|-----------|--------|
| `npu.py` wrapper | ✅ Yes | Shared by 4+ daemons (modeld, stereod, leftd, rightd) |
| `rga.py` functions | ✅ Yes | Shared resize logic + hardware abstraction |
| `accel.py` shim | ✅ Yes | Backward compatibility during migration |
| `inference/` | ❌ No | Over-abstraction, unused |

**Verdict**: Abstraction is justified but implementations are too large

---

### 6. Logging & Error Handling

**Lubancat pattern**:
```python
ret = rknn.load_rknn('model.rknn')
if ret != 0:
    print('Load failed')
    exit(ret)
```

**Current pattern**:
```python
try:
    ret = self._rknn.load_rknn(model_path)
    if ret != 0:
        logger.error(f"Failed to load RKNN model {model_path}: error code {ret}")
        logger.debug(f"Model path: {model_path}, exists: {Path(model_path).exists()}")
        raise RuntimeError(f"Failed to load RKNN model: {ret}")
except Exception as e:
    logger.exception("Unexpected error during model load")
    raise
```

**Gap**: 🔴 10x more code for same outcome

**Recommendation**: Simplify to:
```python
ret = self.rknn.load_rknn(model_path)
if ret != 0:
    raise RuntimeError(f"load_rknn failed: {ret}")
```

---

## Prioritized Action Items

### P0: Delete Dead Code (5 minutes)

```bash
git rm -r common/hardware/rk3588/inference/
find common/hardware/rk3588/tests -name "*pool*" -delete
```

**Impact**: -600 lines, cleaner codebase

---

### P0: Simplify npu.py (30 minutes)

**Remove**:
- Platform detection (line ~50-80) → use config.py
- Debug logging in __init__ (line ~147-155)
- Extra parse_core_mask variants (keep dict only)

**Target**: 299 → 80 lines

**Test**:
```bash
pytest common/hardware/rk3588/tests/test_npu.py
```

---

### P1: Audit rga.py Usage (15 minutes)

**Find actual usage**:
```bash
grep -r "from.*rga import\|rga\.resize" selfdrive/ | cut -d: -f2 | sort -u
```

**Remove unused**:
- If `crop_and_resize` unused → delete
- If `resize_for_depth` == `resize` → merge

**Target**: 221 → 120 lines

---

### P2: Build RGA Native Bindings (2 hours)

**Create** `common/hardware/rk3588/native/rga_bindings.cpp`:
```cpp
#include <pybind11/pybind11.h>
#include <pybind11/numpy.h>
#include "im2d.hpp"

py::array_t<uint8_t> imresize(py::array_t<uint8_t> src, int w, int h) {
    auto buf = src.request();
    auto dst = py::array_t<uint8_t>({h, w, 3});
    auto dst_buf = dst.request();

    rga_buffer_t src_rga = wrapbuffer_virtualaddr(buf.ptr, buf.shape[1], buf.shape[0], RK_FORMAT_BGR_888);
    rga_buffer_t dst_rga = wrapbuffer_virtualaddr(dst_buf.ptr, w, h, RK_FORMAT_BGR_888);

    if (imresize(src_rga, dst_rga) != IM_STATUS_SUCCESS)
        throw std::runtime_error("RGA failed");

    return dst;
}

PYBIND11_MODULE(_rga_native, m) {
    m.def("imresize", &imresize);
}
```

**Add to SConscript**:
```python
env.SharedLibrary(
    target='common/hardware/rk3588/_rga_native',
    source=['common/hardware/rk3588/native/rga_bindings.cpp'],
    LIBS=['rga', 'pybind11']
)
```

---

### P3: Benchmark (optional, 1 hour)

**Test script**:
```python
import time
import cv2
import numpy as np
from openpilot.common.hardware.rk3588 import rga

img = np.random.randint(0, 255, (1080, 1920, 3), dtype=np.uint8)

# Benchmark cv2
start = time.time()
for _ in range(100):
    _ = cv2.resize(img, (640, 640))
cv2_time = (time.time() - start) / 100

# Benchmark RGA (if available)
if rga.is_hardware_available():
    start = time.time()
    for _ in range(100):
        _ = rga.resize(img, 640, 640)
    rga_time = (time.time() - start) / 100
    print(f"cv2: {cv2_time*1000:.2f}ms, RGA: {rga_time*1000:.2f}ms, speedup: {cv2_time/rga_time:.2f}x")
else:
    print(f"cv2: {cv2_time*1000:.2f}ms (RGA not available)")
```

---

## Summary: Gaps vs Lubancat

| Category | Grade | Notes |
|----------|-------|-------|
| **Architecture** | A | ✅ Correct structure (common/ for shared) |
| **Code size** | C+ | ⚠️ 3-5x larger than needed |
| **Dead code** | B- | ⚠️ 600 lines still present |
| **Abstraction** | B+ | ✅ Justified but verbose |
| **Error handling** | C | ⚠️ Too complex for simple failures |
| **Hardware usage** | A | ✅ RGA bindings planned (better than lubancat) |

**Overall**: B+ → A after P0/P1 tasks completed

---

## After Cleanup Targets

| File | Current | Target | Reduction |
|------|---------|--------|-----------|
| `npu.py` | 299 | 80 | -73% |
| `rga.py` | 221 | 120 | -46% |
| `gps.py` | 220 | 220 | 0% (appropriate) |
| **Total** | **740** | **420** | **-43%** |

Plus **-600 lines** dead code removal = **-920 lines total**
