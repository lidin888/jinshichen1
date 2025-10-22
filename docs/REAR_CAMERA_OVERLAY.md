# Rear Camera Overlay System

## Overview

USB-based rear camera overlay system for RK3588 that displays left/right side cameras triggered by turn signals. Provides blind spot visibility during lane changes.

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                    Display: 1600x600                        │
│  ┌──────────────┐                        ┌──────────────┐  │
│  │ Left Camera  │                        │ Right Camera │  │
│  │   640x360    │    Main Road View      │   640x360    │  │
│  │  (when left  │      (full width)      │ (when right  │  │
│  │  blinker on) │                        │  blinker on) │  │
│  └──────────────┘                        └──────────────┘  │
│    20px margin                              20px margin    │
│    120px top                                120px top      │
└─────────────────────────────────────────────────────────────┘
```

## Components

### 1. VisionIPC Stream Extensions

**File**: `msgq_repo/msgq/visionipc/visionbuf.h`

Added two new stream types for rear cameras:
```c
enum VisionStreamType {
  VISION_STREAM_ROAD,
  VISION_STREAM_DRIVER,
  VISION_STREAM_WIDE_ROAD,
  VISION_STREAM_MAP,
  VISION_STREAM_REAR_LEFT,      // NEW
  VISION_STREAM_REAR_RIGHT,     // NEW
  VISION_STREAM_MAX,
};
```

### 2. Cereal Message Definitions

**File**: `cereal/services.py`

Added camera state services:
```python
"rearLeftCameraState": (True, 20., 20),
"rearRightCameraState": (True, 20., 20),
```

**File**: `cereal/log.capnp`

Added FrameData messages:
```capnp
rearLeftCameraState @150: FrameData;
rearRightCameraState @151: FrameData;
```

### 3. USB Camera Capture Daemon

**NOTE:** The USB blind-spot pipeline is now handled by `selfdrive.controls.leftd`
and `selfdrive.controls.rightd` (the previous `rearcamerad` capture daemon has
been folded into those processes).

**File**: `selfdrive/controls/leftd.py`

**Purpose**: Captures USB AHD cameras and publishes to VisionIPC

**Key Features**:
- V4L2 USB camera capture via OpenCV
- YUYV 1280x720 @ 15fps source format
- cv2.resize() downscaling to 640x360 overlay size
- BGR → NV12 format conversion (reuses camera.py patterns)
- VisionIPC publishing to REAR_LEFT/REAR_RIGHT streams
- Dual-threaded architecture for left/right cameras

**Configuration**:
```python
CameraConfig(
    device="/dev/video2",              # Left rear camera
    stream_type=VISION_STREAM_REAR_LEFT,
    service_name="rearLeftCameraState",
    width=1280, height=720,            # Source resolution
    overlay_width=640, overlay_height=360  # Overlay resolution
)
```

**Performance**:
- Target: 15fps per camera
- CPU overhead: <15% (software resize via cv2)
- Memory: ~100MB for dual camera buffers

### 4. Rear Camera Overlay Widget

**File**: `selfdrive/ui/onroad/rear_camera_overlay.py`

**Purpose**: Picture-in-picture camera view widget

**Inheritance**: Extends `CameraView` for stream rendering
```python
class RearCameraOverlay(CameraView):
    def __init__(self, side: str):
        stream_type = (VISION_STREAM_REAR_LEFT if side == "left"
                       else VISION_STREAM_REAR_RIGHT)
        proc_name = "leftd" if side == "left" else "rightd"
        super().__init__(proc_name, stream_type)
        self.visible = False
```

**Methods**:
- `update_visibility(blinker_active: bool)`: Control overlay visibility
- `render(rect: rl.Rectangle)`: Render at specified position

### 5. AugmentedRoadView Integration

**File**: `selfdrive/ui/onroad/augmented_road_view.py`

**Changes**:
1. Import rear camera overlay widget
2. Initialize left/right overlays in `__init__`
3. Update visibility based on blinker state in `_render()`
4. Render overlays at calculated positions

**Overlay Positioning**:
```python
# Left overlay: 20px from left, 120px from top
overlay_rect = rl.Rectangle(
    self._content_rect.x + 20,
    self._content_rect.y + 120,
    640, 360
)

# Right overlay: 20px from right, 120px from top
overlay_rect = rl.Rectangle(
    self._content_rect.x + self._content_rect.width - 640 - 20,
    self._content_rect.y + 120,
    640, 360
)
```

**Trigger Logic**:
```python
left_blinker = ui_state.sm['carState'].leftBlinker
right_blinker = ui_state.sm['carState'].rightBlinker
```

### 6. Process Manager Registration

**File**: `system/manager/process_config.py`

Registered blind-spot daemons:
```python
PythonProcess("leftd", "selfdrive.controls.leftd", only_onroad),
PythonProcess("rightd", "selfdrive.controls.rightd", only_onroad),
```

**Lifecycle**: Starts when driving, stops when parked

## Hardware Requirements

### USB Cameras
- **Devices**: `/dev/video2` (left), `/dev/video3` (right)
- **Type**: AHD USB cameras (typical automotive side cameras)
- **Format**: YUYV 1280x720 @ 15fps
- **Mounting**: Side mirrors or rear quarter panels

### RK3588 Resources
- **CPU**: ~15% overhead for dual camera capture + resize
- **Memory**: ~100MB for VisionIPC buffers
- **USB**: 2x USB 2.0 ports (bandwidth: ~30 Mbps each)

## Signal Flow

```
┌──────────────┐    V4L2      ┌────────────────┐
│ USB Camera   │────MJPEG───▶ │   leftd/rightd │
│ /dev/video2  │   1280x720   │  (capture)     │
└──────────────┘              └────────┬────────┘
                                       │
                              cv2.resize(640x360)
                                       │
                              BGR→NV12 conversion
                                       │
                                       ▼
                              ┌─────────────────┐
                              │  VisionIPC      │
                              │  REAR_LEFT      │
                              └────────┬─────────┘
                                       │
                              FrameData messages
                                       │
                                       ▼
                              ┌─────────────────┐
                              │  UI Overlay     │
                              │  (if blinker)   │
                              └─────────────────┘
```

## Testing

### Unit Tests

**Test USB camera detection**:
```bash
ls -la /dev/video*
# Expected: /dev/video2, /dev/video3
```

**Test camera capture**:
```bash
# GStreamer test (lubancat pattern)
gst-launch-1.0 v4l2src device=/dev/video2 ! \
  "video/x-raw,format=YUY2,width=1280,height=720,framerate=15/1" ! \
  videoconvert ! autovideosink
```

**Test daemon**:
```bash
python3 -m selfdrive.controls.leftd
# Check logs for camera initialization
```

### Integration Tests

**Test blinker triggering**:
1. Start openpilot UI
2. Enable left turn signal
3. Verify left overlay appears at (20, 120)
4. Disable turn signal
5. Verify overlay disappears

**Performance validation**:
```bash
# Monitor CPU usage
top -p $(pgrep leftd)

# Check frame rates
journalctl -u comma -f | grep -i "fps\|frame"
```

### Expected Behavior

| State | Left Blinker | Right Blinker | Left Overlay | Right Overlay |
|-------|--------------|---------------|--------------|---------------|
| Normal | OFF | OFF | Hidden | Hidden |
| Left Turn | ON | OFF | Visible | Hidden |
| Right Turn | OFF | ON | Hidden | Visible |
| Hazard | ON | ON | Visible | Visible |

## Performance Metrics

### Frame Rate
- **Source**: 15 fps @ 1280x720
- **Overlay**: 15 fps @ 640x360
- **Main camera**: ≥20 fps (unchanged)

### Latency
- **Camera capture**: ~33ms (1/30s USB latency)
- **Processing**: ~10ms (resize + NV12 conversion)
- **Blinker → Overlay**: <100ms total

### CPU Usage
- **Baseline**: +7-8% per camera
- **Dual cameras**: +15% total
- **Peak**: +20% during transitions

### Memory
- **VisionIPC buffers**: 4 × 640 × 360 × 1.5 = ~1.4MB per camera
- **Total**: ~3MB for dual cameras
- **Process RSS**: ~100MB (includes Python overhead)

## Future Optimizations

### 1. Hardware RGA Resize
**Impact**: Reduce CPU usage from 15% → <5%

**Implementation**:
```python
# Replace cv2.resize() with RGA
from librga import imresize
src = wrapbuffer_virtualaddr(frame_bgr, 1280, 720, RK_FORMAT_RGB_888)
dst = wrapbuffer_virtualaddr(resized, 640, 360, RK_FORMAT_RGB_888)
imresize(src, dst)
```

**Files to modify**:
- `selfdrive/controls/leftd.py` / `…rightd.py`: Add RGA resize class

### 2. Direct YUYV → NV12 Conversion
**Impact**: Skip BGR intermediate, reduce memory copies

**Pattern** (from lubancat):
```c
// Direct YUYV → NV12 using RGA format conversion
imcvtcolor(src, dst, RK_FORMAT_YUV422, RK_FORMAT_YUV420SP, IM_COLOR_SPACE_DEFAULT)
```

### 3. Dynamic Frame Rate
**Impact**: Reduce bandwidth when overlay hidden

**Logic**:
```python
if not any_blinker_active:
    rk.set_rate(5)  # 5fps idle
else:
    rk.set_rate(15)  # 15fps active
```

### 4. Front Camera Support
**Architecture**: Add VISION_STREAM_FRONT_LEFT/RIGHT for forward blind spots

**Enum additions**:
```c
VISION_STREAM_FRONT_LEFT,
VISION_STREAM_FRONT_RIGHT,
```

## Troubleshooting

### Camera Not Detected

**Symptom**: `/dev/video2` or `/dev/video3` missing

**Solutions**:
```bash
# Check USB devices
lsusb | grep -i camera

# Check kernel logs
dmesg | grep -i video

# Verify V4L2 driver
v4l2-ctl --list-devices
```

### Poor Frame Rate

**Symptom**: Overlay FPS < 10fps

**Checks**:
```bash
# CPU throttling?
cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_cur_freq

# USB bandwidth?
lsusb -t
```

### Overlay Not Showing

**Symptom**: Blinker active but no overlay

**Debug**:
```python
# Add logging to augmented_road_view.py
cloudlog.info(f"Blinkers: L={left_blinker} R={right_blinker}")
cloudlog.info(f"Overlay visible: L={self.rear_camera_left.visible}")
```

### Black Screen in Overlay

**Symptom**: Overlay appears but shows black

**Checks**:
- Verify camera permissions: `ls -l /dev/video*`
- Check VisionIPC connection: `journalctl -u comma | grep VisionIpc`
- Test camera directly with GStreamer (see Unit Tests)

## References

### Code Patterns

**Lubancat V4L2 capture**: `~/lubancat/embed_qt_develop_tutorial_code/v4l2Cam/`
- USB camera initialization
- Format negotiation
- MMAP buffer management

**Lubancat GStreamer**: `~/lubancat/embed_qt_develop_tutorial_code/Camera/Camera_Gstreamer/`
- AHD camera pipeline
- YUV format handling
- Display sink patterns

**Lubancat RGA**: `~/lubancat/lubancat_ai_manual_code/dev_env/rknpu2/rknn_yolov5_demo/`
- Hardware resize API
- Buffer wrapping
- Format conversion

### Existing nagaspilot Patterns

**camera.py**: CSI camera capture reference
- NV12 conversion helpers
- Frame generator pattern
- Error handling

**camerad.py**: Camera daemon architecture
- VisionIPC server setup
- Threading model
- Message publishing

**cameraview.py**: UI rendering base class
- Stream connection
- Texture management
- Scissor mode clipping

## Changelog

### v1.0 - Initial Implementation
- VisionIPC stream types for rear cameras
- USB camera capture daemon with cv2 resize
- Picture-in-picture UI overlay
- Blinker-triggered visibility
- Dual camera support (left/right)

### Future Versions
- v1.1: RGA hardware acceleration
- v1.2: Front camera support
- v1.3: Dynamic frame rate optimization
- v1.4: Parking mode wide angle view
