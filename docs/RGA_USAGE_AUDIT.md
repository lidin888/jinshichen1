# RGA Usage Audit & Boundary Check

**Date**: 2025-10-24
**Purpose**: Comprehensive audit of RGA usage consistency and boundary conditions
**Status**: In Progress

---

## Executive Summary

Consolidated ALL RGA usage to `common/rga_pool.py` (single source of truth).
This audit verifies concept consistency, boundary checks, and proper error handling.

---

## 1. RGA Usage Map

### ✅ Active Consumers (Using common/rga_pool.py)

| Module | Purpose | Input Type | Output | Boundary Checks |
|--------|---------|------------|--------|-----------------|
| **camera.py** | BGR→NV12 conversion | numpy array | NV12 bytes | ⚠️ MISSING |
| **leftd.py** | YOLO preprocessing + NV12 | numpy array | 640x640 RGB + NV12 | ✅ HAS FALLBACK |
| **rightd.py** | YOLO preprocessing + NV12 | numpy array | 640x640 RGB + NV12 | ✅ HAS FALLBACK |
| **stereod.py** | YOLO preprocessing | numpy array | 640x640 RGB | ⚠️ MISSING |
| **modeld.py** | NOT IMPLEMENTED YET | - | - | ❌ TODO |

### ⚠️ Deprecated (Old Implementation)

| Module | Status | Action |
|--------|--------|--------|
| **selfdrive/camerad/rga_resize.py** | Deprecated with warning | Mark for removal |

---

## 2. Concept Consistency Check

### Reference: Lubancat SDK Pattern

From `/home/vcar/lubancat/.../rknn_create_mem_with_rga_demo.cpp:258-283`:

```cpp
// Source buffer setup
src = wrapbuffer_virtualaddr((void*)input_data, img_input_width, img_input_height,
                             RK_FORMAT_RGB_888);

// Destination buffer setup (with alignment)
int wstride = model_in_width + (ALIGN - model_in_width % ALIGN) % ALIGN;
int hstride = model_in_height;
dst = wrapbuffer_fd_t(input_mems[0]->fd, model_in_width, model_in_height,
                      wstride, hstride, RK_FORMAT_RGB_888);

// Validation (IMPORTANT!)
ret = imcheck(src, dst, src_rect, dst_rect);
if (IM_STATUS_NOERROR != ret) {
    printf("%d, check error! %s", __LINE__, imStrError((IM_STATUS)ret));
    return -1;
}

// Resize operation
IM_STATUS STATUS = imresize(src, dst);
```

### Our Implementation Pattern

**File**: `common/rga_pool.py`

```python
# Build source RGA buffer descriptor
src_buf = rga_buffer_t()
if self.input_fd >= 0:
    # DMA-BUF zero-copy path
    src_buf.fd = self.input_fd
    src_buf.vir_addr = 0
elif self.input_array is not None:
    # Numpy array path (for OpenCV compatibility)
    src_buf.fd = -1
    src_buf.vir_addr = self.input_array.ctypes.data

src_buf.width = self.camera_width
src_buf.height = self.camera_height
src_buf.wstride = self.camera_width  # ⚠️ No alignment check!
src_buf.hstride = self.camera_height
src_buf.format = int(RgaSURF_FORMAT.RK_FORMAT_BGR_888)

# Build destination RGA buffer descriptor
dst_buf = rga_buffer_t()
dst_buf.fd = output.dmabuf_fd if output.dmabuf_fd >= 0 else -1
dst_buf.vir_addr = output.virt_addr.ctypes.data
dst_buf.width = output.width
dst_buf.height = output.height
dst_buf.wstride = output.wstride  # ✅ Already aligned in RGAOutput
dst_buf.hstride = output.hstride
dst_buf.format = int(output.format)

# Call RGA hardware resize
ret = self._imresize(src_buf, dst_buf)  # ⚠️ No imcheck() validation!
```

### ⚠️ ISSUES FOUND:

1. **Missing `imcheck()` validation**: Lubancat example validates before resize, we don't!
2. **Source stride not aligned**: We use raw width/height without alignment
3. **No error string reporting**: Lubancat uses `imStrError()` for debugging
4. **Format detection heuristic**: We guess format from array shape (could be wrong)

---

## 3. Boundary Condition Analysis

### 3.1 Input Validation

| Boundary | Check Location | Status |
|----------|----------------|--------|
| **Null input** | `_resize()` line 176 | ✅ Checks `input_fd < 0 and input_array is None` |
| **Empty array** | ❌ NOT CHECKED | ⚠️ MISSING |
| **Invalid dimensions** | ❌ NOT CHECKED | ⚠️ MISSING |
| **Format mismatch** | ❌ NOT CHECKED | ⚠️ MISSING |
| **Out of memory** | ✅ try/except | ✅ OK |

### 3.2 Output Validation

| Boundary | Check Location | Status |
|----------|----------------|--------|
| **Buffer allocation failure** | `RGAOutput._allocate_dmabuf()` | ✅ Fallback to bytearray |
| **RGA operation failure** | `_resize()` line 233 | ✅ Falls back to software |
| **Invalid output size** | ❌ NOT CHECKED | ⚠️ MISSING |
| **Format conversion error** | `_software_resize()` | ✅ try/except |

### 3.3 Edge Cases

| Case | Handling | Status |
|------|----------|--------|
| **Input == Output size** | Performs resize anyway | ⚠️ INEFFICIENT |
| **Very large images** | No limit check | ⚠️ MISSING |
| **Very small images** | No minimum check | ⚠️ MISSING |
| **Aspect ratio mismatch** | Stretches image | ✅ OK (expected) |
| **RGA library missing** | Software fallback | ✅ GOOD |

---

## 4. Error Handling Consistency

### Pattern Across Modules

**camera.py**:
```python
# ✅ GOOD: Proper fallback chain
if HAS_AV:
    return av_conversion()
# Use RGA hardware
self.rga_pool.set_input_array(contiguous)
nv12_output = self.rga_pool.get_output(...)
return nv12_output.to_numpy().tobytes() if nv12_output.valid else self._bgr_to_nv12_manual(contiguous)
```

**leftd.py**:
```python
# ✅ GOOD: Exception handling
try:
    yolo_input = self.rga_pool.resize_for_yolo(frame_proc)
    detections = self.detector.infer(yolo_input)
except Exception as e:
    print(f"⚠️ Left YOLO inference failed: {e}")
```

**stereod.py**:
```python
# ⚠️ INCOMPLETE: No validation that yolo_input is valid!
try:
    yolo_input = self.rga_pool.resize_for_yolo(left_bgr_rect)
    yolo_detections = self.detector.infer(yolo_input)  # ← Could fail if yolo_input is None!
    camera_objects = self._detections_to_camera_objects(yolo_detections, xyz_map)
except Exception as e:
    print(f"⚠️ Stereo YOLO inference failed: {e}")
    camera_objects = []
```

---

## 5. Missing Boundary Checks (CRITICAL)

### 5.1 Input Dimension Validation

**Problem**: No checks for valid input dimensions before RGA operation.

```python
# MISSING in common/rga_pool.py _resize():
if self.input_array is not None:
    if self.input_array.size == 0:
        raise ValueError("Input array is empty")
    if self.input_array.shape[0] <= 0 or self.input_array.shape[1] <= 0:
        raise ValueError(f"Invalid input dimensions: {self.input_array.shape}")
```

### 5.2 Output Dimension Validation

**Problem**: No checks for valid output dimensions.

```python
# MISSING in RGAOutput.__init__():
if width <= 0 or height <= 0:
    raise ValueError(f"Invalid output dimensions: {width}x{height}")
if width > 8192 or height > 8192:  # RGA hardware limit
    raise ValueError(f"Output dimensions exceed RGA limits: {width}x{height}")
```

### 5.3 Format Validation

**Problem**: Format detection is heuristic and could fail silently.

```python
# CURRENT CODE (rga_pool.py:205-212):
if len(self.input_array.shape) == 3 and self.input_array.shape[2] == 3:
    src_buf.format = int(RgaSURF_FORMAT.RK_FORMAT_BGR_888)  # Assumes BGR
elif len(self.input_array.shape) == 2:
    src_buf.format = int(RgaSURF_FORMAT.RK_FORMAT_YCbCr_420_SP)  # Assumes grayscale
else:
    raise ValueError(f"Unsupported input array shape: {self.input_array.shape}")
```

**Issue**: What if input is RGB not BGR? No way to specify!

### 5.4 RGA Return Code Validation

**Problem**: We check `ret != 0` but don't decode the actual error.

**Lubancat does**:
```cpp
if (IM_STATUS_NOERROR != ret) {
    printf("%d, check error! %s", __LINE__, imStrError((IM_STATUS)ret));
    return -1;
}
```

**We should add** (rga_pool.py):
```python
# Need to import RGA status codes
IM_STATUS_SUCCESS = 0
IM_STATUS_NOT_SUPPORTED = -1
IM_STATUS_OUT_OF_MEMORY = -2
# ... etc

if ret == IM_STATUS_NOT_SUPPORTED:
    print(f"⚠️ RGA operation not supported for this format/size")
elif ret == IM_STATUS_OUT_OF_MEMORY:
    print(f"⚠️ RGA out of memory")
elif ret != IM_STATUS_SUCCESS:
    print(f"⚠️ RGA error code: {ret}")
```

---

## 6. Concept Issues vs Lubancat Reference

### Issue 1: Missing imcheck() Validation

**Lubancat always validates**:
```cpp
ret = imcheck(src, dst, src_rect, dst_rect);
if (IM_STATUS_NOERROR != ret) {
    printf("check error! %s", imStrError((IM_STATUS)ret));
    return -1;
}
```

**We skip it**:
```python
# common/rga_pool.py:113
self._imcheck = None  # Disabled for simplicity
```

**Risk**: Invalid operations might crash or produce garbage output.

**Fix**: Implement imcheck() wrapper.

### Issue 2: Source Buffer Alignment

**Lubancat aligns input strides**:
```cpp
int wstride = model_in_width + (ALIGN - model_in_width % ALIGN) % ALIGN;
int hstride = model_in_height;
```

**We don't align source**:
```python
src_buf.wstride = self.camera_width  # No alignment!
src_buf.hstride = self.camera_height
```

**Risk**: RGA might reject unaligned buffers or produce corrupt output.

**Fix**: Apply 16-byte alignment to source dimensions too.

### Issue 3: No DMA-BUF Creation for Source

**Lubancat uses DMA-BUF everywhere**:
```cpp
dst = wrapbuffer_fd_t(input_mems[0]->fd, ...);  // DMA-BUF
```

**We use virtual address for numpy arrays**:
```python
src_buf.vir_addr = self.input_array.ctypes.data  # Virtual address
src_buf.fd = -1  # No DMA-BUF
```

**Status**: This is actually OK - RGA supports both virt_addr and fd paths.

---

## 7. Usage Pattern Consistency

### Good Pattern (leftd.py, rightd.py) ✅

```python
# Initialize once in __init__
self.rga_pool = RGAPool(self.width, self.height, VisionStreamType.VISION_STREAM_REAR_LEFT)

# Use in loop
try:
    yolo_input = self.rga_pool.resize_for_yolo(frame_proc)
    detections = self.detector.infer(yolo_input)
except Exception as e:
    print(f"⚠️ YOLO inference failed: {e}")
```

**Benefits**:
- Pool created once (buffer caching works)
- Exception handling
- Clear fallback path

### Incomplete Pattern (stereod.py) ⚠️

```python
# Initialize once in __init__
self.rga_pool = RGAPool(self.left_cam.W, self.left_cam.H, VisionStreamType.VISION_STREAM_STEREO_LEFT)

# Use in loop
try:
    yolo_input = self.rga_pool.resize_for_yolo(left_bgr_rect)
    yolo_detections = self.detector.infer(yolo_input)  # ⚠️ No validation!
except Exception as e:
    print(f"⚠️ Stereo YOLO inference failed: {e}")
    camera_objects = []
```

**Issues**:
- No check if `yolo_input` is valid before feeding to detector
- Exception handler is broad (hides RGA vs YOLO failures)

### Not Implemented (modeld.py) ❌

```python
# Only imports, never uses!
try:
  from openpilot.common.rga_pool import RGAPool, RgaSURF_FORMAT
  RGA_AVAILABLE = True
except ImportError:
  RGA_AVAILABLE = False
```

**Status**: TODO - integrate RGA for modeld preprocessing (512x256 NV12)

---

## 8. Critical Fixes Required

### Priority 1: Add Input Validation (CRITICAL)

**Location**: `common/rga_pool.py` - `_resize()` method

```python
def _resize(self, output: 'RGAOutput') -> bool:
    # BEFORE: if self.input_fd < 0 and self.input_array is None:

    # ADD THIS:
    if self.input_fd < 0 and self.input_array is None:
        raise ValueError("No input set - call set_input_fd() or set_input_array() first")

    # Validate numpy array input
    if self.input_array is not None:
        if self.input_array.size == 0:
            raise ValueError("Input array is empty")
        if len(self.input_array.shape) < 2:
            raise ValueError(f"Input array must be 2D or 3D, got shape: {self.input_array.shape}")
        h, w = self.input_array.shape[:2]
        if h <= 0 or w <= 0:
            raise ValueError(f"Invalid input dimensions: {w}x{h}")
        if h != self.camera_height or w != self.camera_width:
            raise ValueError(f"Input size {w}x{h} doesn't match camera size {self.camera_width}x{self.camera_height}")
```

### Priority 2: Add Output Dimension Checks

**Location**: `common/rga_pool.py` - `RGAOutput.__init__()`

```python
def __init__(self, width: int, height: int, format: RgaSURF_FORMAT):
    # ADD THIS AT START:
    if width <= 0 or height <= 0:
        raise ValueError(f"Invalid output dimensions: {width}x{height}")

    # RGA hardware limits (from RK3588 specs)
    MAX_WIDTH = 8192
    MAX_HEIGHT = 8192
    if width > MAX_WIDTH or height > MAX_HEIGHT:
        raise ValueError(f"Output dimensions {width}x{height} exceed RGA limits {MAX_WIDTH}x{MAX_HEIGHT}")

    # Continue with existing code...
    self.width = width
    self.height = height
```

### Priority 3: Align Source Buffer Strides

**Location**: `common/rga_pool.py` - `_resize()` method

```python
def _resize(self, output: 'RGAOutput') -> bool:
    # ... existing code ...

    # CHANGE THIS:
    # src_buf.wstride = self.camera_width
    # src_buf.hstride = self.camera_height

    # TO THIS (with alignment):
    ALIGN = 16  # RK3588 requires 16-byte alignment
    src_buf.wstride = self.camera_width + (ALIGN - self.camera_width % ALIGN) % ALIGN
    src_buf.hstride = self.camera_height  # Height doesn't need alignment
```

### Priority 4: Add imcheck() Validation (OPTIONAL)

**Location**: `common/rga_pool.py` - `_resize()` method

```python
# After building src_buf and dst_buf:

# Validate operation (optional but recommended)
if self._imcheck is not None:
    # Create empty rectangles for full-image operation
    src_rect = im_rect()
    dst_rect = im_rect()
    ret = self._imcheck(src_buf, dst_buf, src_rect, dst_rect)
    if ret != 0:
        print(f"⚠️ RGA validation failed (ret={ret}), falling back to software")
        return self._software_resize(output)
```

### Priority 5: Validate RGA Output in Consumers

**Location**: `selfdrive/stereod/stereod.py` (and similar patterns)

```python
# CHANGE THIS:
yolo_input = self.rga_pool.resize_for_yolo(left_bgr_rect)
yolo_detections = self.detector.infer(yolo_input)

# TO THIS (with validation):
yolo_input = self.rga_pool.resize_for_yolo(left_bgr_rect)
if yolo_input is None or yolo_input.size == 0:
    print(f"⚠️ RGA preprocessing failed, skipping YOLO")
    camera_objects = []
else:
    yolo_detections = self.detector.infer(yolo_input)
    camera_objects = self._detections_to_camera_objects(yolo_detections, xyz_map)
```

---

## 9. Recommendations Summary

### Must Fix (Before Production)

1. ✅ **Add input dimension validation** - Prevents crashes
2. ✅ **Add output dimension validation** - Prevents invalid operations
3. ✅ **Align source buffer strides** - Follows RK3588 requirements
4. ⚠️ **Validate RGA output before use** - Prevents feeding bad data to models

### Should Fix (Quality)

5. ⚠️ **Add imcheck() validation** - Early error detection
6. ⚠️ **Better error reporting** - Decode RGA error codes
7. ⚠️ **Skip no-op resizes** - Optimize when input == output size

### Nice to Have

8. ⚠️ **Implement modeld RGA integration** - Complete the migration
9. ⚠️ **Add RGA statistics tracking** - Monitor cache hit rates
10. ⚠️ **Remove old rga_resize.py** - After validation period

---

## 10. Testing Checklist

### Boundary Tests Needed

- [ ] Empty input array
- [ ] Zero dimensions
- [ ] Negative dimensions
- [ ] Dimensions exceeding RGA limits (>8192)
- [ ] Mismatched input size (array size != camera size)
- [ ] Invalid format (4-channel RGBA)
- [ ] RGA library missing
- [ ] Out of memory condition
- [ ] Concurrent access from multiple threads

### Integration Tests Needed

- [ ] camera.py: BGR→NV12 conversion correctness
- [ ] leftd.py: YOLO detections with RGA preprocessing
- [ ] rightd.py: YOLO detections with RGA preprocessing
- [ ] stereod.py: YOLO detections with RGA preprocessing
- [ ] Buffer caching: verify same size reuses buffer
- [ ] Software fallback: verify works when RGA fails
- [ ] Performance: measure RGA vs OpenCV timing

---

## Status

**Current**: Consolidated to single implementation ✅
**Boundary Checks**: Insufficient ⚠️
**Concept Consistency**: Mostly aligned with lubancat ✅
**Critical Fixes**: Required before production ❌

**Next Actions**:
1. Implement Priority 1-3 fixes
2. Test on RK3588 hardware
3. Validate all boundary conditions
4. Complete modeld integration
