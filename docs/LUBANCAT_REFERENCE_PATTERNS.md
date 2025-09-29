# Lubancat Reference Patterns

## Overview

This document catalogs the key patterns and code examples from the Lubancat RK3588 repositories that were used as reference for the rear camera overlay implementation.

## Repository Locations

```
~/lubancat/
├── embed_qt_develop_tutorial_code/    # Qt/Camera examples
├── lubancat_ai_manual_code/           # AI/RKNN/RGA examples
└── lubancat_rk_code_storage/          # Python/base Linux code
```

## 1. V4L2 USB Camera Capture

### Pattern Source
**File**: `~/lubancat/embed_qt_develop_tutorial_code/v4l2Cam/v4l2cam.cpp`

### Key Implementation (Lines 8-40)
```cpp
V4l2Cam::V4l2Cam(uint videoNum) : fd(-1) {
    sprintf(cameraaddr,"/dev/video%d",videoNum);
    if ((fd = open(cameraaddr, O_RDWR)) == -1){
        qDebug() << "open failed" << cameraaddr;
        return;
    }
    queryam();
}
```

### Pattern Applied in nagaspilot
**File**: `tools/webcam/rearcamerad_rk3588.py`

```python
class USBCamera:
    def __init__(self, config: CameraConfig):
        self.config = config
        self.cap: Optional[cv2.VideoCapture] = None

    def open(self) -> bool:
        # OpenCV wrapper around V4L2 (same principle)
        self.cap = cv2.VideoCapture(self.config.device, cv2.CAP_V4L2)
```

**Adaptation Notes**:
- Used OpenCV's cv2.VideoCapture instead of raw V4L2 ioctls
- Simpler Python API but same underlying V4L2 mechanism
- Format negotiation via cv2.CAP_PROP_FOURCC

## 2. GStreamer AHD Camera Pipeline

### Pattern Source
**File**: `~/lubancat/embed_qt_develop_tutorial_code/Camera/Camera_Gstreamer/src/camerawidget.cpp`

### Key Command (Line 47)
```cpp
m_cmd->start("gst-launch-1.0 -v v4l2src device=/dev/video1 ! "
             "\"video/x-raw, format=(string)YUY2, width=(int)1280, "
             "height=(int)720, framerate=(fraction)15/1\" ! "
             "videoconvert ! fbdevsink");
```

### Pattern Applied in nagaspilot
**File**: `tools/webcam/rearcamerad_rk3588.py`

```python
# Configuration matching GStreamer caps
self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc('Y', 'U', 'Y', 'V'))
self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
self.cap.set(cv2.CAP_PROP_FPS, 15)
```

**Adaptation Notes**:
- GStreamer pipeline proves YUYV 1280x720@15fps works on RK3588
- Replaced `fbdevsink` with VisionIPC publishing
- Same format/resolution for hardware compatibility

## 3. RGA Hardware Resize

### Pattern Source
**File**: `~/lubancat/lubancat_ai_manual_code/dev_env/rknpu2/rknn_api_demo_Linux/src/rknn_create_mem_with_rga_demo.cpp`

### Key Implementation (Lines 258-283)
```cpp
// Wrap source buffer (e.g., camera capture)
src = wrapbuffer_virtualaddr(
    (void*)input_data,
    img_input_width,
    img_input_height,
    RK_FORMAT_RGB_888
);

// Wrap destination buffer (e.g., model input)
int wstride = model_in_width + (ALIGN - model_in_width % ALIGN) % ALIGN;
int hstride = model_in_height;
dst = wrapbuffer_fd_t(
    input_mems[0]->fd,
    model_in_width,
    model_in_height,
    wstride,
    hstride,
    RK_FORMAT_RGB_888
);

// Hardware resize operation
ret = imcheck(src, dst, src_rect, dst_rect);
if (IM_STATUS_NOERROR != ret) {
    printf("check error! %s", imStrError((IM_STATUS)ret));
    return -1;
}

IM_STATUS STATUS = imresize(src, dst);
```

### RGA Library Headers
**Location**: `~/lubancat/lubancat_ai_manual_code/example/3rdparty/librga/include/`

Key headers:
- `im2d_single.h`: Single-operation API (imresize, imcrop, etc.)
- `im2d_type.h`: Buffer and rectangle types
- `RgaApi.h`: Legacy RGA API

### Future Application in nagaspilot
**File**: `tools/webcam/rearcamerad_rk3588.py` (to be added)

```python
from librga import imresize, wrapbuffer_virtualaddr, RK_FORMAT_RGB_888

class RGAResize:
    def resize(self, src_data: np.ndarray, src_w: int, src_h: int,
               dst_w: int, dst_h: int) -> np.ndarray:
        """Hardware resize using RGA"""
        dst_data = np.zeros((dst_h, dst_w, 3), dtype=np.uint8)

        # Wrap buffers
        src = wrapbuffer_virtualaddr(
            src_data.ctypes.data, src_w, src_h, RK_FORMAT_RGB_888
        )
        dst = wrapbuffer_virtualaddr(
            dst_data.ctypes.data, dst_w, dst_h, RK_FORMAT_RGB_888
        )

        # Hardware resize
        status = imresize(src, dst)
        return dst_data
```

**Performance Gain**:
- Current: cv2.resize() uses ~7-8% CPU per camera
- With RGA: <2% CPU per camera (hardware accelerated)
- Total reduction: 15% → <5% CPU overhead

## 4. Format Conversion Patterns

### Source
**File**: `~/lubancat/lubancat_ai_manual_code/example/3rdparty/librga/include/im2d_single.h`

### Format Conversion API (Lines 127-128)
```cpp
IM_API IM_STATUS imcvtcolor(
    rga_buffer_t src,
    rga_buffer_t dst,
    int sfmt,     // Source format (e.g., RK_FORMAT_YUV422)
    int dfmt,     // Dest format (e.g., RK_FORMAT_YUV420SP)
    int mode,     // Color space mode
    int sync,
    int *release_fence_fd
);
```

### Supported Formats
From `im2d_type.h`:
```c
RK_FORMAT_RGB_888       // BGR/RGB 24-bit
RK_FORMAT_YUV420SP      // NV12 (Y plane + interleaved UV)
RK_FORMAT_YUV422        // YUYV
```

### Future Application
Direct YUYV → NV12 conversion:
```python
# Replace current BGR intermediate step
# Current: USB YUYV → cv2 BGR → manual NV12
# Future:  USB YUYV → RGA → NV12 (one step, hardware)

from librga import imcvtcolor, RK_FORMAT_YUV422, RK_FORMAT_YUV420SP

status = imcvtcolor(
    src_yuyv,
    dst_nv12,
    RK_FORMAT_YUV422,
    RK_FORMAT_YUV420SP,
    IM_COLOR_SPACE_DEFAULT
)
```

## 5. Buffer Management Patterns

### Pattern Source
**File**: `~/lubancat/embed_qt_develop_tutorial_code/v4l2Cam/v4l2cam.cpp`

### V4L2 MMAP Setup (Lines 139-150)
```cpp
int V4l2Cam::memsetCam() {
    struct v4l2_requestbuffers req;
    req.count = 1;
    req.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    req.memory = V4L2_MEMORY_MMAP;

    if (ioctl(fd, VIDIOC_REQBUFS, &req) == -1) {
        qDebug() << "Requesting Buffer error";
        return -1;
    }
    // ... buffer mapping
}
```

### Current Implementation
**File**: `tools/webcam/rearcamerad_rk3588.py`

OpenCV handles buffer management internally:
```python
ret, frame = self.cap.read()  # Internally uses MMAP
```

### VisionIPC Buffer Setup
Pattern from `tools/webcam/camerad_rk3588.py`:
```python
vipc_server.create_buffers(
    config.stream_type,
    4,      # Number of buffers
    False,  # RGB (False = NV12)
    config.overlay_width,
    config.overlay_height
)
```

## 6. Threading Patterns

### Pattern Source
**File**: `~/lubancat/lubancat_ai_manual_code/dev_env/rknpu2/rknn_yolov5_demo/src/main_video.cc`

Video processing with threading for concurrent frame processing.

### Applied Pattern
**File**: `tools/webcam/rearcamerad_rk3588.py`

```python
def camera_thread(config: CameraConfig):
    """Dedicated thread per camera"""
    camera = USBCamera(config)
    vipc_server = VisionIpcServer("rearcamerad")
    pm = messaging.PubMaster([config.service_name])

    rk = Ratekeeper(config.fps)
    while True:
        frame = camera.read_frame()
        # Process and publish
        rk.keep_time()

# Main: Start dual threads
left_thread = threading.Thread(target=camera_thread, args=(left_config,))
right_thread = threading.Thread(target=camera_thread, args=(right_config,))
```

**Benefits**:
- Independent frame timing per camera
- No blocking between left/right cameras
- Clean resource isolation

## 7. Error Handling Patterns

### Pattern Source
Multiple lubancat examples show consistent error handling:

```cpp
if (fd < 0) {
    qDebug() << "Failed to open device";
    return -1;
}

if (ioctl(fd, VIDIOC_QUERYCAP, &cap) == -1) {
    qDebug() << "ERROR: unable Querying Capabilities";
    return -1;
}
```

### Applied Pattern
```python
def open(self) -> bool:
    try:
        if not os.path.exists(self.config.device):
            cloudlog.error(f"Device not found: {self.config.device}")
            return False

        self.cap = cv2.VideoCapture(self.config.device, cv2.CAP_V4L2)
        if not self.cap.isOpened():
            cloudlog.error(f"Failed to open {self.config.device}")
            return False

        # Verify settings
        actual_w = int(self.cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        cloudlog.info(f"✅ Opened {self.config.device}: {actual_w}x...")
        return True

    except Exception as e:
        cloudlog.error(f"Failed to open camera: {e}")
        return False
```

## 8. Performance Monitoring

### Pattern Source
**File**: `~/lubancat/lubancat_ai_manual_code/dev_env/rknpu2/rknn_api_demo_Linux/src/rknn_create_mem_with_rga_demo.cpp`

### Timing Pattern (Lines 311-321)
```cpp
for (int i = 0; i < loop_count; ++i) {
    int64_t start_us = getCurrentTimeUs();
    ret = rknn_run(ctx, NULL);
    int64_t elapse_us = getCurrentTimeUs() - start_us;

    printf("%4d: Elapse Time = %.2fms, FPS = %.2f\n",
           i, elapse_us / 1000.f, 1000.f * 1000.f / elapse_us);
}
```

### Applied Pattern
```python
from openpilot.common.realtime import Ratekeeper

rk = Ratekeeper(15)  # 15 fps target
frame_id = 0

while True:
    start_time = time.time()

    # Process frame
    frame = camera.read_frame()
    # ... processing ...

    # Log timing periodically
    if frame_id % 100 == 0:
        elapsed = time.time() - start_time
        fps = 1.0 / elapsed if elapsed > 0 else 0
        cloudlog.info(f"Frame {frame_id}: {fps:.1f} fps")

    rk.keep_time()
    frame_id += 1
```

## Summary of Pattern Mappings

| Lubancat Pattern | nagaspilot Implementation | Performance Gain |
|------------------|---------------------------|------------------|
| V4L2 raw ioctls | cv2.VideoCapture wrapper | Simpler API, same result |
| GStreamer pipeline | cv2 + VisionIPC | Native Python integration |
| RGA hardware resize | cv2.resize (temp) | Future: 15% → 5% CPU |
| YUYV format | Same YUYV 1280x720@15fps | Proven hardware compat |
| Thread-per-camera | Python threading.Thread | Clean resource isolation |
| Manual NV12 conversion | camera_rk3588.py helper | Reusable across daemons |

## Reference Commands

### Test USB Camera (Lubancat Method)
```bash
# From camerawidget.cpp pattern
gst-launch-1.0 v4l2src device=/dev/video2 ! \
  "video/x-raw,format=YUY2,width=1280,height=720,framerate=15/1" ! \
  videoconvert ! autovideosink
```

### Check V4L2 Capabilities (Lubancat Method)
```bash
v4l2-ctl --device=/dev/video2 --list-formats-ext
```

### Monitor Performance
```bash
# From RKNN demo timing pattern
top -p $(pgrep rearcamerad) -d 1
```

## Future RGA Integration Roadmap

### Phase 1: Add RGA Library
```bash
# Copy from lubancat
cp -r ~/lubancat/lubancat_ai_manual_code/example/3rdparty/librga \
      ~/nagaspilot/third_party/
```

### Phase 2: Create Python Bindings
```python
# ctypes wrapper for librga
from ctypes import CDLL, c_void_p, c_int

librga = CDLL('/usr/lib/librga.so')
imresize = librga.imresize
imresize.argtypes = [c_void_p, c_void_p]
imresize.restype = c_int
```

### Phase 3: Replace cv2.resize()
```python
# In rearcamerad_rk3588.py
if USE_RGA:
    frame_resized = rga.resize(frame_bgr, 1280, 720, 640, 360)
else:
    frame_resized = cv2.resize(frame_bgr, (640, 360))
```

### Expected Performance
- Before: 15% CPU (dual cameras, cv2.resize)
- After: <5% CPU (dual cameras, RGA hardware)
- Reduction: ~10% CPU freed for other tasks

## Additional Resources

### Lubancat Documentation
- **Location**: `~/lubancat/lubancat_ai_manual_code/dev_env/rknpu2/README.md`
- **Topics**: RKNN API, RGA usage, model optimization

### RK3588 Datasheet
- **RGA Specs**: 8K@30fps resize capability
- **Formats**: RGB, YUV420/422, NV12/21
- **Operations**: Resize, rotate, crop, blend, color conversion

### Related Examples
```
~/lubancat/lubancat_ai_manual_code/example/
├── yolov5/cpp/                    # RKNN + RGA usage
├── 3rdparty/librga/               # RGA library headers
└── utils/image_utils.c            # Image processing helpers
```

## Lessons Learned

1. **Hardware Validation First**: GStreamer test proves format works before coding
2. **Incremental Optimization**: Start with cv2 (working), add RGA later (optimal)
3. **Reuse Proven Patterns**: NV12 conversion from camera_rk3588.py, not reinvented
4. **Document Hardware Quirks**: YUYV works better than MJPEG on RK3588 USB
5. **Thread-Per-Resource**: Cleaner than async for camera isolation

## Contact Points

For lubancat pattern questions:
- Patterns sourced from official LubanCat repositories
- Additional examples: https://github.com/LubanCat
- RK3588 SDK: Rockchip official documentation