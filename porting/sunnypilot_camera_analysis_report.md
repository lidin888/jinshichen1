# SunnypilotPC Camera Analysis Report
## RK3588 Dual Camera Implementation Strategy for Nagaspilot

### Executive Summary

This analysis examines sunnypilot-pc camera implementation to understand RK3588 dual camera setup patterns for porting to nagaspilot. The target configuration involves RK3588 CSI port 0 with MCLK 0 and MCLK 1, using 2-lane configuration (0x03C10 each) for road camera and wide camera setup.

### SunnypilotPC Camera Architecture Overview

#### 1. Camera Hardware Abstraction Layer

**File Locations:**
- `/home/exo/sunnypilot-pc/system/camerad/cameras/hw.h` - Camera configuration definitions
- `/home/exo/sunnypilot-pc/system/camerad/cameras/camera_common.h` - Common camera interfaces
- `/home/exo/sunnypilot-pc/system/camerad/cameras/spectra.h` - Qualcomm Spectra ISP interface

**Key Architecture Components:**
```cpp
struct CameraConfig {
  int camera_num;                    // Camera index (0, 1, 2)
  VisionStreamType stream_type;      // VISION_STREAM_WIDE_ROAD, VISION_STREAM_ROAD, etc.
  float focal_len;                   // Focal length in millimeters
  const char *publish_name;          // Message queue topic name
  bool enabled;                      // Runtime enable/disable
  uint32_t phy;                      // CSI PHY assignment
  bool vignetting_correction;        // ISP vignetting correction
  SpectraOutputType output_type;     // ISP_IFE_PROCESSED, ISP_BPS_PROCESSED
};
```

**Camera Configuration Examples:**
```cpp
// Wide road camera (camera 0)
WIDE_ROAD_CAMERA_CONFIG = {
  .camera_num = 0,
  .stream_type = VISION_STREAM_WIDE_ROAD,
  .focal_len = 1.71,
  .phy = CAM_ISP_IFE_IN_RES_PHY_0,
  .output_type = ISP_IFE_PROCESSED,
};

// Road camera (camera 1)
ROAD_CAMERA_CONFIG = {
  .camera_num = 1,
  .stream_type = VISION_STREAM_ROAD,
  .focal_len = 8.0,
  .phy = CAM_ISP_IFE_IN_RES_PHY_1,
  .output_type = ISP_IFE_PROCESSED,
};
```

#### 2. Sensor Implementation Structure

**Supported Sensors in SunnypilotPC:**
- **AR0231**: `/home/exo/sunnypilot-pc/system/camerad/sensors/ar0231.cc`
  - MCLK: 19.2MHz
  - Resolution: 1928x1208
  - MIPI Format: RAW 12-bit

- **OX03C10**: `/home/exo/sunnypilot-pc/system/camerad/sensors/ox03c10.cc`
  - MCLK: 24MHz
  - Resolution: 1928x1208
  - MIPI Format: RAW 12-bit

- **OS04C10**: `/home/exo/sunnypilot-pc/system/camerad/sensors/os04c10.cc`
  - MCLK: 24MHz
  - Resolution: 2688x1520
  - MIPI Format: RAW 12-bit

**Sensor Base Class Structure:**
```cpp
class SensorInfo {
public:
  virtual std::vector<i2c_random_wr_payload> getExposureRegisters(...) const;
  virtual float getExposureScore(...) const;
  virtual int getSlaveAddress(int port) const;

  // Hardware specifications
  uint32_t frame_width, frame_height;
  uint32_t frame_stride;
  uint32_t mclk_frequency;           // Master clock frequency
  uint32_t mipi_format;              // MIPI CSI format
  uint32_t bits_per_pixel;
  uint32_t bayer_pattern;

  // I2C configuration
  std::vector<i2c_random_wr_payload> start_reg_array;
  std::vector<i2c_random_wr_payload> init_reg_array;
};
```

#### 3. CSI and MCLK Configuration

**CSI PHY Configuration** (`/home/exo/sunnypilot-pc/system/camerad/cameras/spectra.cc`):
```cpp
void SpectraCamera::configCSIPHY() {
  // Open CSI PHY device for camera number
  csiphy_fd = open_v4l_by_name_and_index("cam-csiphy-driver", cc.camera_num);

  // Configure CSI lane settings
  csiphy_info->lane_mask = 0x1f;           // 5-lane mask (4 data + 1 clock)
  csiphy_info->lane_assign = 0x3210;       // Lane assignment pattern
  csiphy_info->lane_cnt = 0x4;             // 4-lane configuration
  csiphy_info->settle_time = MIPI_SETTLE_CNT * 200000000ULL;
  csiphy_info->data_rate = 48000000;       // 48MHz data rate
}
```

**MCLK Configuration** (`/home/exo/sunnypilot-pc/system/camerad/cameras/spectra.cc`):
```cpp
// Power up sequence with MCLK setting
power->power_settings[0].power_seq_type = 0;
power->power_settings[0].config_val_low = sensor->mclk_frequency;
```

#### 4. Dual Camera Processing Pipeline

**Main Camera Thread** (`/home/exo/sunnypilot-pc/system/camerad/cameras/camera_qcom2.cc`):
```cpp
void camerad_thread() {
  // Initialize ISP master
  SpectraMaster m;
  m.init();

  // Initialize all cameras from configuration
  std::vector<std::unique_ptr<CameraState>> cams;
  for (const auto &config : ALL_CAMERA_CONFIGS) {
    auto cam = std::make_unique<CameraState>(&m, config);
    cam->init(&v, device_id, ctx);
    cams.emplace_back(std::move(cam));
  }

  // Main processing loop
  for (auto &cam : cams) {
    if (cam->camera.enabled) {
      cam->camera.sensors_start();
    }
  }
}
```

**Camera Exposure Areas** (Multi-camera exposure control):
```cpp
// Different exposure rectangles for each camera type
std::vector<std::pair<Rect, float>> ae_targets = {
  std::make_pair((Rect){96, 250, 1734, 524}, 567.0),  // wide camera
  std::make_pair((Rect){96, 160, 1734, 986}, 2648.0), // road camera
  std::make_pair((Rect){96, 242, 1736, 906}, 567.0)   // driver camera
};
```

### RK3588 Target Configuration Analysis

#### 1. Target Hardware Setup
- **Platform**: RK3588 with dual CSI interfaces
- **CSI Port**: CSI port 0 (primary)
- **MCLK Configuration**: MCLK 0 and MCLK 1 (dual clock sources)
- **Lane Configuration**: 2-lane setup (0x03C10 each camera)
- **Camera Setup**: Road camera + Wide camera

#### 2. Key Differences from SunnypilotPC
- **ISP Architecture**: RK3588 uses different ISP than Qualcomm Spectra
- **CSI Configuration**: RK3588 has different CSI PHY configuration
- **Lane Count**: Target uses 2-lane instead of 4-lane configuration
- **MCLK Sources**: Dual MCLK sources (0 and 1) instead of single source

### V4L2 Alternative Implementation

**SunnypilotPC also provides V4L2-based camera implementation** (`/home/exo/sunnypilot-pc/tools/webcam/`):

```python
# Simplified V4L2 camera access
class Camera:
  def __init__(self, cam_type_state, stream_type, camera_id):
    self.container = av.open(camera_id)  # Can use /dev/videoX
    self.video_stream = self.container.streams.video[0]

  def read_frames(self):
    for frame in self.container.decode(self.video_stream):
      img = frame.to_rgb().to_ndarray()[:,:, ::-1]
      yuv = Camera.bgr2nv12(img)
      yield yuv.data.tobytes()
```

### Nagaspilot Structure Comparison

#### 1. Existing Camera Infrastructure
- **Hardware Detection**: `/home/exo/nagaspilot/system/hardware/tici/hardware.py`
- **Camera Daemon**: `/home/exo/nagaspilot/system/camerad/main.cc`
- **Camera Configs**: `/home/exo/nagaspilot/system/camerad/cameras/hw.h`

#### 2. V4L2 Webcam Support
**Nagaspilot already has V4L2 webcam support** (`/home/exo/nagaspilot/tools/webcam/camerad.py`):
```python
# Multi-camera V4L2 setup
CAMERAS = [
  CameraType("roadCameraState", VisionStreamType.VISION_STREAM_ROAD, ROAD_CAM),
  CameraType("wideRoadCameraState", VisionStreamType.VISION_STREAM_WIDE_ROAD, WIDE_CAM),
]

# Device mapping
cam_device = f"/dev/video{c.cam_id}" if platform.system() != "Darwin" else c.cam_id
```

### Step-by-Step Porting Strategy

#### Phase 1: RK3588 Hardware Detection and Abstraction

**1.1 Create RK3588 Hardware Class**
- Location: `/home/exo/nagaspilot/system/hardware/rk3588/`
- Base on: existing `tici/hardware.py`
- Key additions:
  - RK3588 device tree detection
  - Thermal zone mapping for 8-core ARM
  - NPU detection and configuration
  - Dual MCLK source management

**1.2 Update Hardware Factory**
- Modify: `/home/exo/nagaspilot/system/hardware/__init__.py`
- Add RK3588 detection logic:
```python
RK3588 = os.path.exists('/proc/device-tree/model') and 'rk3588' in open('/proc/device-tree/model', 'rb').read().decode('utf-8', errors='ignore').lower()
```

#### Phase 2: Camera Sensor Implementation

**2.1 Dual MCLK RK3588 Camera Configuration**
Create new camera configuration for RK3588 dual camera setup:

```cpp
// RK3588 dual camera configuration
const CameraConfig RK3588_ROAD_CAMERA_CONFIG = {
  .camera_num = 0,
  .stream_type = VISION_STREAM_ROAD,
  .focal_len = 8.0,
  .publish_name = "roadCameraState",
  .enabled = !getenv("DISABLE_ROAD"),
  .phy = 0,  // CSI port 0
  .mclk_id = 0,  // MCLK 0
  .lane_count = 2,  // 2-lane configuration
  .lane_config = 0x03C10,
};

const CameraConfig RK3588_WIDE_CAMERA_CONFIG = {
  .camera_num = 1,
  .stream_type = VISION_STREAM_WIDE_ROAD,
  .focal_len = 1.71,
  .publish_name = "wideRoadCameraState",
  .enabled = !getenv("DISABLE_WIDE_ROAD"),
  .phy = 0,  // CSI port 0 (shared)
  .mclk_id = 1,  // MCLK 1
  .lane_count = 2,  // 2-lane configuration
  .lane_config = 0x03C10,
};
```

**2.2 RK3588 CSI Driver Interface**
Implement RK3588-specific CSI configuration:

```cpp
class RK3588Camera {
private:
  int csi_fd;
  int mclk_fd;

public:
  void configRK3588CSIPHY(int csi_port, int mclk_id, int lane_count);
  void setMCLK(int mclk_id, uint32_t frequency);
  bool probeCamera(int i2c_bus, uint16_t i2c_addr);
};

void RK3588Camera::configRK3588CSIPHY(int csi_port, int mclk_id, int lane_count) {
  // Open RK3588 CSI device
  csi_fd = open(f"/dev/rkcif_mipi_lvds{csi_port}", O_RDWR);

  // Configure 2-lane MIPI CSI
  struct rkcif_mipi_info mipi_info = {
    .lane_num = lane_count,
    .data_rate = 800,  // Mbps
    .settle_time_hs = 33,
  };

  // Set MCLK
  setMCLK(mclk_id, sensor->mclk_frequency);
}
```

#### Phase 3: V4L2 Integration Alternative

**3.1 Simple V4L2 Implementation** (Recommended starting point)
Extend existing nagaspilot webcam support for RK3588:

```python
# RK3588 dual camera V4L2 setup
def detect_rk3588_cameras():
  cameras = []
  # Check for RK3588 camera devices
  for i in range(8):  # Check /dev/video0 through /dev/video7
    device_path = f"/dev/video{i}"
    if os.path.exists(device_path):
      try:
        # Probe device capabilities
        cap = cv2.VideoCapture(device_path)
        if cap.isOpened():
          cameras.append({
            'device': device_path,
            'width': int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
            'height': int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
          })
          cap.release()
      except:
        continue
  return cameras

# Configure dual camera setup
RK3588_ROAD_CAM = os.getenv("RK3588_ROAD_CAM", "0")  # /dev/video0
RK3588_WIDE_CAM = os.getenv("RK3588_WIDE_CAM", "2")  # /dev/video2

CAMERAS = [
  CameraType("roadCameraState", VisionStreamType.VISION_STREAM_ROAD, RK3588_ROAD_CAM),
  CameraType("wideRoadCameraState", VisionStreamType.VISION_STREAM_WIDE_ROAD, RK3588_WIDE_CAM),
]
```

**3.2 RK3588 Camera Pipeline Configuration**
Configure camera pipeline parameters for optimal RK3588 performance:

```python
def configure_rk3588_camera(device_path, camera_type):
  cap = cv2.VideoCapture(device_path)

  if camera_type == "road":
    # High resolution for road camera
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1920)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 1080)
    cap.set(cv2.CAP_PROP_FPS, 30)
  elif camera_type == "wide":
    # Lower resolution for wide camera
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    cap.set(cv2.CAP_PROP_FPS, 30)

  # Set format to MJPEG for better performance
  cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc('M','J','P','G'))

  return cap
```

#### Phase 4: Hardware-Specific Optimizations

**4.1 RK3588 NPU Integration**
Leverage existing ONNX model support for RK3588 NPU acceleration:
- Models available: `driving_policy.onnx`, `driving_vision.onnx`
- Backend detection: Modify `selfdrive/modeld/modeld.py` for RK3588 NPU

**4.2 Thermal Management**
Implement RK3588-specific thermal management:
```python
class RK3588Hardware(HardwareBase):
  def get_thermal_config(self) -> ThermalConfig:
    return ThermalConfig(
      cpu=ThermalZone(trip_temp=85, target_temp=65),  # RK3588 A76/A55 cores
      gpu=ThermalZone(trip_temp=85, target_temp=65),  # Mali-G610 GPU
      npu=ThermalZone(trip_temp=80, target_temp=60),  # RK3588 NPU
    )
```

### Implementation Timeline and Priorities

#### Phase 1 (Week 1): Hardware Foundation
1. Create RK3588 hardware detection
2. Implement basic thermal management
3. Add NPU detection capabilities

#### Phase 2 (Week 2): V4L2 Camera Integration
1. Extend webcam support for dual cameras
2. Implement RK3588 camera detection
3. Configure camera pipelines

#### Phase 3 (Week 3): Camera Optimization
1. Fine-tune exposure and image quality
2. Implement camera synchronization
3. Optimize frame rates and resolution

#### Phase 4 (Week 4): Integration Testing
1. End-to-end testing with vision models
2. Performance optimization
3. Stability testing

### Code Reuse Opportunities

#### 1. Direct Code Reuse from SunnypilotPC
- **Camera Configuration Structure**: `/home/exo/sunnypilot-pc/system/camerad/cameras/hw.h`
- **Sensor Base Classes**: `/home/exo/sunnypilot-pc/system/camerad/sensors/sensor.h`
- **V4L2 Camera Interface**: `/home/exo/sunnypilot-pc/tools/webcam/camera.py`

#### 2. Adaptation Required
- **CSI PHY Configuration**: Replace Qualcomm Spectra with RK3588 CSI
- **MCLK Management**: Implement dual MCLK source control
- **Hardware Detection**: Add RK3588-specific device tree detection

#### 3. New Implementation Needed
- **RK3588 Hardware Class**: Based on existing PC hardware class
- **RK3588 Camera Driver Interface**: New CSI driver interface
- **NPU Backend Integration**: RK3588 NPU acceleration support

### Key Files for Reference

#### SunnypilotPC Camera Implementation:
- `/home/exo/sunnypilot-pc/system/camerad/cameras/hw.h` - Camera configurations
- `/home/exo/sunnypilot-pc/system/camerad/cameras/spectra.cc` - CSI/MCLK configuration
- `/home/exo/sunnypilot-pc/system/camerad/sensors/ox03c10.cc` - Sensor implementation example
- `/home/exo/sunnypilot-pc/tools/webcam/camerad.py` - V4L2 multi-camera setup

#### Nagaspilot Target Locations:
- `/home/exo/nagaspilot/system/hardware/` - Hardware detection
- `/home/exo/nagaspilot/system/camerad/cameras/` - Camera implementation
- `/home/exo/nagaspilot/tools/webcam/` - V4L2 camera support

### Recommended Approach

**Start with V4L2 Implementation**: The V4L2 approach offers the fastest path to working dual cameras on RK3588, leveraging existing nagaspilot webcam infrastructure while avoiding complex CSI driver development.

**Migrate to Native CSI Later**: Once V4L2 implementation is stable, consider implementing native RK3588 CSI driver support for optimal performance and lower latency.

This strategy balances rapid prototyping with long-term optimization goals, following the successful patterns demonstrated in sunnypilot-pc's camera architecture.