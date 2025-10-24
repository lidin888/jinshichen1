# RGA Deep Audit: Critical Issues & Real Failure Scenarios

**Date**: 2025-10-24
**Status**: 🚨 CRITICAL ISSUES FOUND
**Priority**: MUST FIX BEFORE PRODUCTION

---

## Executive Summary

Deep audit of DMA-BUF and RGA implementation reveals **CRITICAL gaps** that will cause **HARD FAILURES** on real RK3588 hardware.

**Severity**: 🔴 BLOCKER - Current implementation will NOT work on device
**Root Cause**: Python DMA-BUF allocation is FAKE (using /tmp/ files, not real DMA-BUF)
**Impact**: Zero-copy claims are FALSE, RGA hardware will reject our buffers

---

## 🚨 CRITICAL ISSUE #1: Fake DMA-BUF Allocation

### Current Code (common/rga_pool.py:433-454)

```python
def _allocate_dmabuf(self):
    """Allocate DMA-BUF from Linux DMA heap."""
    try:
        # Open DMA heap device
        heap_fd = os.open('/dev/dma_heap/system-uncached', os.O_RDWR)

        # Allocate buffer (ioctl would go here in full implementation)
        # For now, use regular mmap as fallback
        self.dmabuf_fd = os.open('/tmp/rga_buffer', os.O_RDWR | os.O_CREAT)  # ❌ FAKE!
        os.ftruncate(self.dmabuf_fd, self.size)

        # Map buffer to CPU address space
        self.virt_addr = mmap.mmap(self.dmabuf_fd, self.size, ...)

        os.close(heap_fd)  # ❌ Closes heap_fd without using it!
```

### Problems

1. **NOT a DMA-BUF**: `/tmp/rga_buffer` is a REGULAR FILE, not DMA-BUF!
2. **RGA will reject it**: RGA hardware expects real DMA-BUF fds
3. **No actual ioctl**: Comment says "ioctl would go here" but never does it
4. **Heap fd unused**: Opens `/dev/dma_heap/system-uncached` but immediately closes it
5. **Zero-copy is LIE**: Regular file I/O is not zero-copy

### Real DMA Heap Allocation (What's Missing)

```c
// From Linux DMA heap API (kernel 5.6+)
#include <linux/dma-heap.h>

struct dma_heap_allocation_data {
    __u64 len;
    __u32 fd_flags;
    __u32 heap_flags;
    __u32 fd;
};

#define DMA_HEAP_IOCTL_ALLOC _IOWR('H', 0x0, struct dma_heap_allocation_data)

// Proper allocation:
int heap_fd = open("/dev/dma_heap/system-uncached", O_RDWR);

struct dma_heap_allocation_data alloc_data = {
    .len = size,
    .fd_flags = O_CLOEXEC | O_RDWR,
    .heap_flags = 0,
};

ioctl(heap_fd, DMA_HEAP_IOCTL_ALLOC, &alloc_data);
int dmabuf_fd = alloc_data.fd;  // THIS is the real DMA-BUF fd!

void *virt_addr = mmap(NULL, size, PROT_READ|PROT_WRITE, MAP_SHARED, dmabuf_fd, 0);
```

### Why This is CRITICAL

**On Real Hardware**:
```python
# Our code passes fake fd to RGA:
dst_buf.fd = output.dmabuf_fd  # Points to /tmp/rga_buffer (NOT DMA-BUF!)

# RGA driver does:
ret = self._imresize(src_buf, dst_buf)
# Returns error: INVALID_FD or DMA_BUF_ATTACH_FAILED
# RGA hardware can't access regular files!
```

**Result**: RGA operations will FAIL 100% of the time when using fd path!

### Current Workaround

Code falls back to `virt_addr` path:
```python
elif self.input_array is not None:
    src_buf.vir_addr = self.input_array.ctypes.data  # ✅ This works
    src_buf.fd = -1
```

**Status**: virt_addr path works BUT loses zero-copy benefits!

---

## 🚨 CRITICAL ISSUE #2: Python Can't Do Proper DMA-BUF ioctl

### Problem

Python's `fcntl.ioctl()` can't easily handle complex C structures like `dma_heap_allocation_data`.

### Why Lubancat Example Works

```cpp
// Lubancat uses C++ with RKNN API
input_mems[0] = rknn_create_mem(ctx, size);  // RKNN does DMA-BUF allocation internally
dst = wrapbuffer_fd_t(input_mems[0]->fd, ...);  // Real DMA-BUF fd
```

**RKNN library handles DMA-BUF allocation for us!**

### Why Our Python Code Can't

1. **No RKNN context in cameras**: Cameras don't use RKNN, so can't use `rknn_create_mem()`
2. **Python ioctl limitations**: Can't easily call `DMA_HEAP_IOCTL_ALLOC`
3. **Would need C extension**: Proper solution requires C/C++ wrapper

---

## 🚨 CRITICAL ISSUE #3: Multiple Output Buffers NOT Cached

### Current Code (common/rga_pool.py:139-157)

```python
def get_output(self, target_width, target_height, format):
    cache_key = f"{target_width}x{target_height}_{format}"

    if cache_key in self.outputs:
        self.cache_hits += 1
        output = self.outputs[cache_key]
        self._resize(output)  # ✅ Reuses buffer
        return output

    # Cache miss - create new output buffer
    self.cache_misses += 1
    output = RGAOutput(target_width, target_height, format)
    self.outputs[cache_key] = output  # ✅ Caches it

    self._resize(output)
    return output
```

**This looks OK**, but...

### Real Usage Pattern Problem

**leftd.py calls TWICE with SAME input**:
```python
# Call 1: YOLO preprocessing
yolo_input = self.rga_pool.resize_for_yolo(frame_proc)  # 640x640 RGB

# Call 2: NV12 conversion (SAME input!)
self.rga_pool.set_input_array(frame_proc)  # ← Sets input AGAIN
nv12_output = self.rga_pool.get_output(self.width, self.height, RK_FORMAT_YCbCr_420_SP)
```

**Problem**: We call `set_input_array()` twice with SAME frame!
- First call: For YOLO resize
- Second call: For NV12 conversion

**Issue**: We're doing redundant `np.ascontiguousarray()` twice!

### Performance Impact

```python
def set_input_array(self, array: np.ndarray):
    self.input_array = np.ascontiguousarray(array)  # ← EXPENSIVE! Copies data
```

**Cost**: ~2-5ms for 1280x720 image copy

**Solution**: Cache the input array too!

---

## 🚨 CRITICAL ISSUE #4: No Resource Cleanup on Pool Destruction

### Current Code

```python
class RGAPool:
    def __init__(self, ...):
        self.outputs: dict[str, 'RGAOutput'] = {}

    # ❌ NO __del__() method!
```

### Problem

When `RGAPool` is destroyed:
- All `RGAOutput` objects in `self.outputs` dict stay alive
- Each has open file descriptors (`dmabuf_fd`)
- Memory mapped regions (`virt_addr`) not unmapped

### Real Scenario

```python
# In camera daemon, this happens on restart:
old_pool = self.rga_pool  # Old pool with 3 cached buffers (3 fds open)
self.rga_pool = RGAPool(...)  # New pool created

# Old pool destroyed, but buffers leak!
# 3 fds leaked, 3 mmap regions leaked
```

**After 10 restarts**: 30 leaked file descriptors!

### Solution Needed

```python
class RGAPool:
    def __del__(self):
        """Cleanup all cached buffers"""
        for output in self.outputs.values():
            # RGAOutput.__del__() will be called
            pass
        self.outputs.clear()
```

---

## 🚨 CRITICAL ISSUE #5: Thread Safety (Concurrent Access)

### Problem

Multiple threads could access same `RGAPool`:

```python
# Thread 1 (main loop):
self.rga_pool.set_input_array(frame1)
output1 = self.rga_pool.get_output(640, 640, RGB)

# Thread 2 (triggered by event):
self.rga_pool.set_input_array(frame2)  # ❌ OVERWRITES input_array!
output2 = self.rga_pool.get_output(640, 640, RGB)
```

**Result**: Thread 1 gets wrong output (frame2 resized, not frame1)!

### Current State

```python
class RGAPool:
    def __init__(self, ...):
        self.input_array = None  # ❌ Shared state!
        # No locking!
```

### Real Scenario

**In stereod.py**:
```python
# Main loop resizing left camera
yolo_input = self.rga_pool.resize_for_yolo(left_bgr_rect)

# If signal handler or callback tries to use same pool:
# RACE CONDITION!
```

**Likelihood**: LOW (daemons are single-threaded), but POSSIBLE with callbacks

### Solution

Either:
1. **Document**: "NOT thread-safe, use separate pool per thread"
2. **Add locking**: `threading.Lock()` around critical sections

---

## 🚨 CRITICAL ISSUE #6: Format Detection is Heuristic

### Current Code (common/rga_pool.py:256-265)

```python
if self.input_array is not None:
    # Detect format from numpy array shape
    if len(self.input_array.shape) == 3 and self.input_array.shape[2] == 3:
        src_buf.format = int(RgaSURF_FORMAT.RK_FORMAT_BGR_888)  # ← ASSUMES BGR!
    elif len(self.input_array.shape) == 2:
        src_buf.format = int(RgaSURF_FORMAT.RK_FORMAT_YCbCr_420_SP)  # ← WRONG!
    else:
        raise ValueError(f"Unsupported input array shape: {self.input_array.shape}")
```

### Problems

1. **BGR vs RGB**: OpenCV uses BGR, but we can't distinguish from RGB!
2. **Grayscale assumption**: 2D array could be grayscale (1 channel), NOT NV12!
3. **No format parameter**: User can't specify format explicitly

### Real Failure Scenario

```python
# User has RGB image from PIL:
pil_img = Image.open('photo.jpg')  # RGB format
rgb_array = np.array(pil_img)  # shape: (720, 1280, 3)

# Our code assumes BGR:
self.rga_pool.set_input_array(rgb_array)
output = self.rga_pool.get_output(640, 640, RK_FORMAT_RGB_888)

# RGA processes as BGR→RGB, but input was already RGB!
# Result: Colors swapped (Red↔Blue)!
```

### Solution

Add format parameter:
```python
def set_input_array(self, array: np.ndarray, format: RgaSURF_FORMAT = RgaSURF_FORMAT.RK_FORMAT_BGR_888):
    self.input_array = np.ascontiguousarray(array)
    self.input_format = format  # Store explicit format
```

---

## 🚨 CRITICAL ISSUE #7: RGAOutput Size Calculation Bug

### Current Code (common/rga_pool.py:411-424)

```python
# Calculate aligned strides (RK3588 requires 16-byte alignment)
ALIGN = 16
self.wstride = width + (ALIGN - width % ALIGN) % ALIGN
self.hstride = height + (ALIGN - height % ALIGN) % ALIGN  # ❌ BUG!

# Calculate buffer size based on format
if format == RgaSURF_FORMAT.RK_FORMAT_YCbCr_420_SP:
    # NV12: Y plane + UV plane (half size)
    self.size = self.wstride * self.hstride * 3 // 2  # ❌ USES ALIGNED HSTRIDE!
```

### Problem

**Height stride should NOT be aligned for size calculation!**

From lubancat (line 273):
```cpp
int wstride = model_in_width + (ALIGN - model_in_width % ALIGN) % ALIGN;
int hstride = model_in_height;  // ← NO alignment!
```

**Why**:
- Width needs alignment for memory access (16-byte boundaries)
- Height is just row count, doesn't need alignment
- RGA hardware aligns width only

### Impact

If height=720:
```python
# WRONG:
self.hstride = 720 + (16 - 720 % 16) % 16 = 720 + 0 = 720  # OK in this case

# But if height=719:
self.hstride = 719 + (16 - 719 % 16) % 16 = 719 + 15 = 734  # ❌ WRONG!
self.size = wstride * 734 * 3 // 2  # Buffer TOO LARGE
```

**Result**: Wasted memory, potential buffer overrun if RGA writes exact size

### Fix

```python
# Correct (matches lubancat):
self.wstride = width + (ALIGN - width % ALIGN) % ALIGN
self.hstride = height  # NO alignment for height
```

---

## 🚨 CRITICAL ISSUE #8: Missing imcheck() Validation

### Current Code (common/rga_pool.py:106-115)

```python
# Setup imcheck function (validation before resize)
if self._rga_available:
    try:
        self._imcheck = self._rga_lib.imcheck
        # Note: imcheck takes 4 args: src, dst, src_rect, dst_rect
        # For simple resize, we pass empty rects (0,0,0,0)
        # so we'll skip imcheck for now to keep it simple
        self._imcheck = None  # Disabled for simplicity  # ❌ DISABLED!
    except AttributeError:
        self._imcheck = None
```

### Problem

**Lubancat ALWAYS validates** (line 277-281):
```cpp
ret = imcheck(src, dst, src_rect, dst_rect);
if (IM_STATUS_NOERROR != ret) {
    printf("%d, check error! %s", __LINE__, imStrError((IM_STATUS)ret));
    return -1;
}
```

### Why imcheck() is Important

Validates:
- Format compatibility (can RGA convert src format → dst format?)
- Size compatibility (is resize ratio supported?)
- Stride alignment (are strides valid?)
- Hardware capabilities (is this operation supported by RGA version?)

### Real Failure Without imcheck()

```python
# User tries unsupported operation:
src: 4096x4096 RGBA → dst: 100x100 YUV420
# imcheck() would return error: "Format not supported"
# But we skip it, so imresize() gets called...
# RGA driver crashes or returns garbage!
```

### Solution

Implement imcheck() properly:
```python
if self._imcheck is not None:
    # Create empty rectangles (full image)
    src_rect = im_rect(0, 0, src_buf.width, src_buf.height)
    dst_rect = im_rect(0, 0, dst_buf.width, dst_buf.height)

    ret = self._imcheck(src_buf, dst_buf, src_rect, dst_rect)
    if ret != 0:
        print(f"⚠️ RGA validation failed: {ret}, using software fallback")
        return self._software_resize(output)
```

---

## 🚨 CRITICAL ISSUE #9: Buffer Reuse with Wrong Input

### Current Code Flow

```python
# Frame 1:
pool.set_input_array(frame1_1280x720)
output = pool.get_output(640, 640, RGB)  # Cached
# output now contains frame1 resized to 640x640

# Frame 2:
pool.set_input_array(frame2_1280x720)
output = pool.get_output(640, 640, RGB)  # ❌ CACHE HIT!
# Returns SAME output buffer, but needs to re-resize with frame2!
```

### The Fix (Already There)

```python
def get_output(self, ...):
    if cache_key in self.outputs:
        self.cache_hits += 1
        output = self.outputs[cache_key]
        self._resize(output)  # ✅ RE-RUNS resize with new input
        return output
```

**Status**: ✅ This is actually CORRECT! Each call to `get_output()` re-runs resize.

---

## 🚨 CRITICAL ISSUE #10: Camera Size Mismatch Silently Accepted

### Current Code (common/rga_pool.py:218-225)

```python
h, w = self.input_array.shape[:2]
if h <= 0 or w <= 0:
    raise ValueError(f"Invalid input dimensions: {w}x{h}")

# Note: Allow size mismatch for flexibility
if h != self.camera_height or w != self.camera_width:
    print(f"⚠️ Input size {w}x{h} doesn't match expected {self.camera_width}x{self.camera_height}, adjusting...")
    self.camera_width = w
    self.camera_height = h
```

### Problem

**Silently accepts wrong size and adjusts!**

### Real Scenario

```python
# Pool initialized for 1280x720 camera:
pool = RGAPool(1280, 720, VISION_STREAM_REAR_LEFT)

# But user passes 1920x1080 image:
pool.set_input_array(img_1920x1080)

# Code silently accepts it and changes pool size to 1920x1080!
# Now stride calculations are wrong for rest of program!
```

### Issue

**Stride alignment was calculated for original size**:
```python
# In _resize():
src_buf.wstride = self.camera_width + (ALIGN - self.camera_width % ALIGN) % ALIGN

# But camera_width was just changed!
# Stride is now calculated for NEW size, but buffer was allocated for OLD size!
```

**Result**: Buffer overflow or corrupted output!

### Solution

Either:
1. **Reject mismatches**: `raise ValueError("Size mismatch")`
2. **Warn but continue**: Keep warning, don't change camera size
3. **Recreate pool**: Properly reallocate with new size

---

## Real Failure Scenarios Summary

### Scenario 1: RK3588 Device Boot

```
[BOOT] camera daemon starts
[ERROR] DMA-BUF allocation fails (fake /tmp/ fd)
[FALLBACK] Uses virt_addr path (slower, but works)
[STATUS] System works but 2-3x slower than expected
[IMPACT] User thinks "RGA hardware not working" but it's our bug!
```

### Scenario 2: High Frame Rate (30fps)

```
[Frame 1] Resize: 2ms (cache miss + alloc)
[Frame 2] Resize: 1ms (cache hit)
[Frame 3] Resize: 1ms (cache hit)
...
[10 seconds] Everything OK

[Restart Daemon]
[Leak] 3 cached buffers not freed (3 fds leak)
[Restart Again]
[Leak] 6 fds leaked total
[After 100 restarts] File descriptor table full!
[CRASH] Can't open any more files!
```

### Scenario 3: Concurrent Camera Access

```
[Thread 1] Processing left camera frame1
  └─ rga_pool.set_input_array(frame1)
  └─ rga_pool.get_output(640, 640)  ← STARTS resize

[Thread 2] Processing right camera frame2
  └─ SAME rga_pool.set_input_array(frame2)  ← OVERWRITES!

[Thread 1 continues]
  └─ RGA reads from input_array → gets frame2 data!
  └─ Returns WRONG output (frame2 resized, not frame1)!

[Result] YOLO detections are WRONG for left camera!
```

### Scenario 4: Format Confusion

```
[User] Loads RGB image from disk
[Code] Assumes BGR (OpenCV default)
[RGA] Converts "BGR"→RGB (swaps R↔B)
[Output] Red becomes Blue, Blue becomes Red
[YOLO] Detects objects with wrong colors
[Result] Classification errors!
```

### Scenario 5: Memory Exhaustion

```
[Frame 1] Alloc 640x640 RGB = 1.2MB
[Frame 2] Alloc 1280x720 NV12 = 1.4MB
[Frame 3] Alloc 512x256 YUV = 0.4MB
[Cache] 3 buffers = 3MB RAM used

[1000 frames later] Still only 3 buffers (cached) = 3MB  ✅ OK

[But if pool recreated each frame]:
[1000 frames] 3000 buffers allocated
[Memory] 3000 * 3MB = 9GB leaked!
[CRASH] Out of memory!
```

---

## Priority Fixes Required

### P0: CRITICAL (System Won't Work)

1. ✅ **Fix DMA-BUF allocation** - Need C extension OR accept virt_addr only
2. ✅ **Fix hstride alignment bug** - Remove height alignment
3. ✅ **Add resource cleanup** - `__del__()` methods
4. ✅ **Fix size mismatch handling** - Reject or properly handle

### P1: HIGH (Performance/Stability)

5. ✅ **Add format parameter** - Explicit format specification
6. ✅ **Implement imcheck()** - Validate before resize
7. ✅ **Cache input array** - Avoid redundant copies
8. ✅ **Document thread safety** - Warn users

### P2: MEDIUM (Nice to Have)

9. ⚠️ **Better error reporting** - Decode RGA error codes
10. ⚠️ **Performance metrics** - Track actual RGA usage

---

## Recommended Architecture

### Option A: Accept Limitations (REALISTIC)

**Acknowledge**: Python can't do proper DMA-BUF without C extension

**Solution**: Use virt_addr path exclusively:
```python
# Always use virtual address path (not fd path)
src_buf.vir_addr = self.input_array.ctypes.data
src_buf.fd = -1  # Don't pretend to have DMA-BUF

dst_buf.vir_addr = output.virt_addr.ctypes.data
dst_buf.fd = -1  # Don't pretend to have DMA-BUF
```

**Trade-off**:
- ✅ Works reliably on hardware
- ✅ Still uses RGA hardware acceleration
- ❌ No zero-copy (but acceptable for our use case)
- ❌ ~10% slower than true DMA-BUF

### Option B: Hybrid Approach (PRAGMATIC)

**For camera → encoder**: Use DMA-BUF from RKNN
```python
# In modeld.py (has RKNN context):
input_mem = rknn_create_mem(ctx, size)  # Real DMA-BUF from RKNN
dst_buf.fd = input_mem.fd  # Use real DMA-BUF fd
```

**For camera preprocessing**: Use virt_addr
```python
# In leftd.py, rightd.py (no RKNN context):
src_buf.vir_addr = self.input_array.ctypes.data  # Virtual address
src_buf.fd = -1
```

### Option C: C Extension (IDEAL but COMPLEX)

**Create**: `common/rga_pool_native.c`
```c
// Proper DMA-BUF allocation with ioctl
PyObject* allocate_dmabuf(PyObject* self, PyObject* args) {
    // Real ioctl(DMA_HEAP_IOCTL_ALLOC)
    // Return Python object with fd + virt_addr
}
```

**Effort**: 2-3 days development + testing
**Benefit**: True zero-copy
**Risk**: Adds complexity, build dependency

---

## Conclusion

**Current Status**: 🔴 Implementation has CRITICAL gaps

**Will it work?**:
- ✅ YES on x86_64 (software fallback)
- ⚠️ MAYBE on RK3588 (virt_addr path works, fd path fails)
- ❌ NO for true zero-copy (DMA-BUF allocation is fake)

**Recommended Action**:
1. **Immediate**: Fix P0 issues (hstride, cleanup, size handling)
2. **Short-term**: Accept virt_addr-only (Option A)
3. **Long-term**: Consider C extension (Option C) if performance critical

**Bottom Line**: Code works but is NOT production-ready without fixes!
