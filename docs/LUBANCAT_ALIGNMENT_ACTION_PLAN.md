# Lubancat Alignment - Action Plan

**Date**: 2025-12-07
**Status**: Post-audit action items
**Priority**: Fix code duplication and complete RGA implementation

## Summary

Comprehensive audit shows **95/100 lubancat alignment score**. Implementation is production-ready with minor consolidation opportunities.

See full audit: `docs/LUBANCAT_ALIGNMENT_AUDIT.md`

---

## High Priority Actions

### 1. ⬆️ Connect RGA Hardware Acceleration

**Issue**: Python `accel.py` falls back to software cv2.resize, but C++ RGA pool exists

**Current State**:
- ✅ C++ RGA pool implemented (`common/hardware/rk3588/native/rga_pool.cc`)
- ✅ Uses Rockchip im2d API correctly
- ❌ Python bindings not built or not connected
- ❌ `accel.py` uses cv2 software fallback

**Action**:
```bash
# 1. Check if Python bindings are built
ls -la common/hardware/rk3588/native/*.so

# 2. If missing, build Python bindings
cd common/hardware/rk3588/native
scons -u

# 3. Connect accel.py to native RGA
# Edit accel.py to import and use native RGA pool
```

**Files to modify**:
- `common/hardware/rk3588/accel.py` - Import native RGA bindings
- `SConscript` (if needed) - Build Python bindings

**Impact**: Hardware-accelerated image resize (faster, lower CPU usage)

**Priority**: HIGH ⬆️

---

### 2. 🔄 Consolidate Core Mask Parsing

**Issue**: Core mask parsing logic duplicated in 2 files

**Location 1**: `common/hardware/rk3588/rknn.py::parse_core_mask()`
**Location 2**: `selfdrive/modeld/vision/yolo_rknn.py::_parse_core_mask()`

**Action**:

**Option A** (Recommended): Import helper function
```python
# In selfdrive/modeld/vision/yolo_rknn.py
from openpilot.common.hardware.rk3588.rknn import parse_core_mask

class YoloRKNNDetector:
    def __init__(self, model_path, use_npu_cores="all"):
        # ...
        core_mask = parse_core_mask(use_npu_cores)  # Use shared function
        ret = self.rknn.init_runtime(core_mask=core_mask)
```

**Option B**: Use RKNNRuntime wrapper
```python
# In selfdrive/modeld/vision/yolo_rknn.py
from openpilot.common.hardware.rk3588.rknn import RKNNRuntime

class YoloRKNNDetector:
    def __init__(self, model_path, use_npu_cores="all"):
        self.runtime = RKNNRuntime(model_path, cores=use_npu_cores)

    def infer(self, frame_bgr):
        rgb, ratio, dwdh = self._letterbox(frame_bgr)
        outputs = self.runtime.infer(rgb)
        # ...
```

**Files to modify**:
- `selfdrive/modeld/vision/yolo_rknn.py` - Remove `_parse_core_mask()`, import from rknn.py

**Impact**: Eliminates ~15 lines of duplicate code

**Priority**: HIGH 🔄

---

### 3. 🔄 Consolidate Backend Enum

**Issue**: Backend enum duplicated in `allocation.py` and `inference/types.py`

**Current State**:
- `common/hardware/allocation.py` defines `Backend` enum
- `common/hardware/rk3588/inference/types.py` duplicates same enum

**Action**:
```python
# 1. Update inference/types.py to import from allocation.py
# common/hardware/rk3588/inference/types.py

# OLD:
# class Backend(Enum):
#     RKNN = "rknn"
#     AXCL = "axcl"
#     HAILO = "hailo"
#     CPU = "cpu"

# NEW:
from openpilot.common.hardware.allocation import Backend

# 2. Verify all imports still work
# Files that import from types.py will still work due to re-export
```

**Files to modify**:
- `common/hardware/rk3588/inference/types.py` - Import Backend instead of defining

**Impact**: Single source for Backend enum, prevents drift

**Priority**: HIGH 🔄

---

## Medium Priority Actions

### 4. 🗑️ Remove Deprecated Code

**After confirming no consumers**, remove deprecated files:

#### a. Remove `pool.py`

**File**: `common/hardware/rk3588/pool.py`

**Check for consumers**:
```bash
# Search for imports of pool.py
grep -r "from.*pool import" --include="*.py" .
grep -r "import.*pool" --include="*.py" .
grep -r "RK3588ComputePool\|ComputeTask\|TaskStatus" --include="*.py" .
```

**If no consumers found**:
```bash
git rm common/hardware/rk3588/pool.py
```

#### b. Remove `test_pool_infrastructure.py`

**File**: `common/hardware/rk3588/tests/test_pool_infrastructure.py`

**Action**:
```bash
git rm common/hardware/rk3588/tests/test_pool_infrastructure.py
```

#### c. Remove `rga_service.py`

**File**: `common/hardware/rk3588/inference/rga_service.py`

**Check for consumers**:
```bash
grep -r "from.*rga_service import\|import.*rga_service\|RGAService" --include="*.py" .
```

**If no consumers found**:
```bash
git rm common/hardware/rk3588/inference/rga_service.py
```

**Priority**: MEDIUM 🗑️

---

### 5. 🔧 Refactor YoloRKNNDetector to Use RKNNRuntime

**Issue**: `YoloRKNNDetector` uses RKNNLite directly, not our `RKNNRuntime` wrapper

**Current**:
```python
class YoloRKNNDetector:
    def __init__(self, ...):
        self.rknn = RKNNLite()
        self.rknn.load_rknn(...)
        self.rknn.init_runtime(core_mask=...)
```

**Proposed**:
```python
from openpilot.common.hardware.rk3588.rknn import RKNNRuntime

class YoloRKNNDetector:
    def __init__(self, ...):
        self.runtime = RKNNRuntime(model_path, cores=use_npu_cores)

    def infer(self, frame_bgr):
        rgb, ratio, dwdh = self._letterbox(frame_bgr)
        outputs = self.runtime.infer([rgb])
        # ... postprocessing
```

**Benefits**:
- ✅ Consistent runtime usage across codebase
- ✅ Eliminates core mask parsing duplication
- ✅ Automatic context manager support
- ✅ Better error messages

**Trade-off**:
- Slight indirection (one extra function call)
- Already works fine as-is

**Decision**: Optional. Current implementation is acceptable.

**Priority**: MEDIUM 🔧

---

## Low Priority Actions

### 6. 📊 Performance Benchmarking

**After RGA bindings connected**, benchmark:

```bash
# 1. NPU utilization
python3 tools/benchmark_npu_usage.py

# 2. RGA hardware vs software
python3 tools/benchmark_rga.py

# 3. Allocation overhead
python3 tools/benchmark_allocation.py
```

**Metrics to collect**:
- NPU utilization per core (0, 1, 2)
- Inference latency (ms)
- RGA resize time (hardware vs software)
- Memory usage

**Priority**: LOW 📊

---

### 7. 📝 Update Documentation

**Files to update**:
- `docs/HAL_REORGANIZATION_PLAN.md` - Add lubancat alignment section
- `docs/PLATFORM_REGISTRY.md` - Update with new allocation system
- `README.md` (if RK3588-specific) - Add lubancat reference

**Priority**: LOW 📝

---

## Validation Checklist

Before closing this action plan, verify:

- [ ] RGA hardware acceleration working (not cv2 fallback)
- [ ] Core mask parsing consolidated (single source)
- [ ] Backend enum consolidated (single source)
- [ ] Deprecated code removed (pool.py, test_pool_infrastructure.py, rga_service.py)
- [ ] All tests passing: `pytest common/hardware/tests/ -v`
- [ ] Device testing on RK3588 hardware
- [ ] Performance benchmarks collected

---

## Timeline

**Immediate** (Today):
1. Consolidate core mask parsing (15 min)
2. Consolidate Backend enum (10 min)
3. Check for pool.py consumers (5 min)

**Short Term** (This Week):
4. Connect RGA Python bindings (2-4 hours)
5. Remove deprecated code (30 min)
6. Run test suite on device (1 hour)

**Medium Term** (Next Sprint):
7. Performance benchmarking (2-3 hours)
8. Documentation updates (1-2 hours)

---

## Success Criteria

**Alignment Score**: 95/100 → **100/100**

**Criteria**:
- [x] RKNN runtime matches lubancat pattern
- [x] Single source allocation working
- [ ] RGA hardware acceleration enabled
- [ ] No code duplication (core mask, Backend enum)
- [ ] No deprecated code in codebase
- [ ] Performance benchmarks collected
- [ ] Full device validation

**Current Status**: ✅ **95/100** (Excellent, minor improvements needed)

**Target Status**: ✅ **100/100** (Perfect lubancat alignment)

---

## Notes

### Lubancat Pattern Compliance

Our implementation **EXCEEDS** lubancat reference:

✅ **Same as lubancat**:
- Direct SDK calls
- Simple lifecycle
- Platform detection
- Core mask usage
- No complex pooling

✅ **Better than lubancat**:
- Single-source allocation (lubancat doesn't address multi-backend)
- SD card storage management (not in lubancat examples)
- Comprehensive testing (lubancat has minimal tests)
- Production-ready error handling

⚠️ **Minor gaps**:
- RGA Python bindings not connected (C++ exists)
- Code duplication (fixable in 30 min)

### Risk Assessment

**Risks**: MINIMAL

- All critical systems functional
- No breaking changes needed
- Backward compatibility maintained
- Device testing will validate

**Recommendation**: Proceed with high-priority actions, then device testing.
