# NagasPilot Camera Hardware Configuration (RK3588)

**Platform:** Rockchip RK3588
**Date:** 2025-10-23

## Camera Hardware Layout

### 1. **Road Camera** (Front-Facing Main)
- **Sensor:** 0x03C10 (likely AR0330 or similar 3MP sensor)
- **Interface:** MIPI-CSI
- **CSI Port:** CSI0
- **Data Lanes:** Lane 0 & Lane 1
- **Purpose:** Primary road view for autonomous driving
- **Resolution:** Likely 1920x1080 or 1280x720
- **Frame Rate:** 20-30 fps

### 2. **Wide Road Camera** (Front-Facing Wide)
- **Sensor:** 0x03C10 (same as road camera)
- **Interface:** MIPI-CSI
- **CSI Port:** CSI0
- **Data Lanes:** Lane 2 & Lane 3
- **Purpose:** Wide-angle road view for peripheral awareness
- **Resolution:** Likely 1920x1080 or 1280x720
- **Frame Rate:** 20-30 fps

### 3. **Stereo Cameras** (Depth Perception)
- **Sensors:** IMX415 (Left + Right pair)
- **Lens:** 2.8mm focal length
- **Baseline:** 80mm separation (stereo baseline distance)
- **Interface:** MIPI-CSI via DPHY
- **DPHY Assignment:**
  - **DPHY 0:** Stereo Left Camera
  - **DPHY 1:** Stereo Right Camera
- **Purpose:** Depth estimation, 3D perception, obstacle detection
- **Resolution:** 3840x2160 (8MP) or configured lower for real-time
- **Frame Rate:** 20-30 fps

### 4. **Surround Cameras** (Left + Right)
- **Interface:** USB (CVBS/AHD converted to USB)
- **Purpose:** Side view awareness, blind spot monitoring
- **Resolution:** Typically 640x480 or 720x480 (CVBS limitation)
- **Frame Rate:** 25-30 fps

---

## MIPI-CSI Lane Assignments (Critical for V4L2 Configuration)

```
RK3588 CSI Configuration:
┌─────────────────────────────────────┐
│ CSI0 (4 lanes total)                │
│  ├─ Lane 0 & Lane 1 → Road Camera   │
│  └─ Lane 2 & Lane 3 → Wide Camera   │
└─────────────────────────────────────┘

┌─────────────────────────────────────┐
│ DPHY (Separate Interface)           │
│  ├─ DPHY 0 → Stereo Left (IMX415)   │
│  └─ DPHY 1 → Stereo Right (IMX415)  │
└─────────────────────────────────────┘

┌─────────────────────────────────────┐
│ USB                                  │
│  ├─ USB Port 1 → Left Surround      │
│  └─ USB Port 2 → Right Surround     │
└─────────────────────────────────────┘
```

---

## V4L2 Device Mapping (Typical)

Based on RK3588 device tree and kernel driver registration order:

```
/dev/video0  → Road Camera (CSI0 Lane 0-1)
/dev/video1  → Wide Road Camera (CSI0 Lane 2-3)
/dev/video2  → Stereo Left Camera (DPHY 0)
/dev/video3  → Stereo Right Camera (DPHY 1)
/dev/video4  → Left Surround (USB)
/dev/video5  → Right Surround (USB)
```

**Note:** Actual device numbers may vary depending on kernel module load order. Use `v4l2-ctl --list-devices` to verify.

---

## Synchronization Requirements

### Time-Critical Cameras (Hardware Sync Recommended)
- **Road + Wide:** Should be synchronized (same CSI0 interface helps)
- **Stereo Left + Right:** **MUST** be hardware-synchronized for depth accuracy
  - Requires external trigger or VSYNC sync
  - Frame timestamp difference must be < 1ms

### Non-Critical Cameras
- **Surround cameras:** Can be asynchronous (USB introduces natural jitter anyway)

---

## Camera Pipeline Architecture

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│ Road        │────▶│             │     │             │
│ (CSI0 L0-1) │     │             │     │             │
└─────────────┘     │             │     │             │
                    │   V4L2      │────▶│   RGA       │
┌─────────────┐     │  Capture    │     │  Resize     │
│ Wide        │────▶│             │     │ & Convert   │
│ (CSI0 L2-3) │     │             │     │             │
└─────────────┘     │             │     │             │
                    └─────────────┘     └─────────────┘
┌─────────────┐              │                 │
│ Stereo L    │──────────────┘                 │
│ (DPHY 0)    │                                │
└─────────────┘                                ▼
                                        ┌─────────────┐
┌─────────────┐                         │    RKNN     │
│ Stereo R    │────────────────────────▶│  Inference  │
│ (DPHY 1)    │                         │   (NPU)     │
└─────────────┘                         └─────────────┘
                                               │
┌─────────────┐                                │
│ Surround L  │────────────┐                   │
│ (USB)       │            │                   │
└─────────────┘            ▼                   ▼
                    ┌─────────────┐     ┌─────────────┐
┌─────────────┐     │   Camera    │     │   Vision    │
│ Surround R  │────▶│ Calibration │────▶│  Pipeline   │
│ (USB)       │     │  & Fusion   │     │ (tracking,  │
└─────────────┘     └─────────────┘     │  planning)  │
                                        └─────────────┘
```

---

## Device Tree Configuration (Reference)

The camera lanes are configured in RK3588 device tree. Typical DTS snippet:

```dts
&mipi_dcphy0 {
    status = "okay";

    ports {
        #address-cells = <1>;
        #size-cells = <0>;

        port@0 {
            reg = <0>;
            csidphy0_out: endpoint {
                remote-endpoint = <&stereo_left_in>;
                data-lanes = <1 2 3 4>;
            };
        };
    };
};

&mipi_dcphy1 {
    status = "okay";

    ports {
        port@0 {
            reg = <0>;
            csidphy1_out: endpoint {
                remote-endpoint = <&stereo_right_in>;
                data-lanes = <1 2 3 4>;
            };
        };
    };
};

&mipi_csi2 {
    status = "okay";

    ports {
        #address-cells = <1>;
        #size-cells = <0>;

        port@0 {
            reg = <0>;
            csi0_in: endpoint@0 {
                remote-endpoint = <&road_camera_out>;
                data-lanes = <1 2>;  /* Lane 0-1 */
            };
            csi0_in: endpoint@1 {
                remote-endpoint = <&wide_camera_out>;
                data-lanes = <3 4>;  /* Lane 2-3 */
            };
        };
    };
};
```

---

## V4L2 Initialization Code Pattern

### Road & Wide Cameras (CSI0)
```c
// Road camera (Lane 0-1)
int road_fd = open("/dev/video0", O_RDWR);
struct v4l2_format fmt = {
    .type = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE,
    .fmt.pix_mp = {
        .width = 1920,
        .height = 1080,
        .pixelformat = V4L2_PIX_FMT_NV12,
        .field = V4L2_FIELD_NONE,
        .num_planes = 2,  // Y + UV planes
    }
};
ioctl(road_fd, VIDIOC_S_FMT, &fmt);

// Wide camera (Lane 2-3) - same pattern, different /dev/video1
```

### Stereo Cameras (DPHY)
```c
// Stereo left (DPHY 0)
int stereo_left_fd = open("/dev/video2", O_RDWR);
struct v4l2_format fmt = {
    .type = V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE,
    .fmt.pix_mp = {
        .width = 1920,  // Or full 3840x2160 if needed
        .height = 1080,
        .pixelformat = V4L2_PIX_FMT_NV12,
        .field = V4L2_FIELD_NONE,
        .num_planes = 2,
    }
};
ioctl(stereo_left_fd, VIDIOC_S_FMT, &fmt);

// Stereo right (DPHY 1) - mirror configuration
```

### USB Surround Cameras
```c
// Left surround
int surround_left_fd = open("/dev/video4", O_RDWR);
struct v4l2_format fmt = {
    .type = V4L2_BUF_TYPE_VIDEO_CAPTURE,  // Single-plane for USB
    .fmt.pix = {
        .width = 640,
        .height = 480,
        .pixelformat = V4L2_PIX_FMT_MJPEG,  // Or YUYV
        .field = V4L2_FIELD_NONE,
    }
};
ioctl(surround_left_fd, VIDIOC_S_FMT, &fmt);
```

---

## Timing & Synchronization

### Frame Capture Timing
```
Road/Wide: Typically alternate frames or simultaneous (CSI0 mux)
Stereo:    MUST be synchronized (hardware trigger or software sync)
Surround:  Asynchronous, timestamp-based alignment
```

### Timestamp Handling
```cpp
// Get precise frame timestamp from V4L2
struct v4l2_buffer buf;
ioctl(fd, VIDIOC_DQBUF, &buf);

uint64_t frame_time_ns = buf.timestamp.tv_sec * 1000000000ULL +
                         buf.timestamp.tv_usec * 1000ULL;

// Use for sensor fusion and synchronization
```

---

## Calibration Requirements

### Stereo Cameras (Critical)
- **Intrinsic calibration:** Focal length, principal point, distortion
- **Extrinsic calibration:** Rotation, translation between left/right
- **Baseline measurement:** Verify 80mm physical distance
- **Rectification:** Required for efficient stereo matching

### Multi-Camera System
- **Camera-to-vehicle transform:** Position, orientation relative to vehicle
- **Time synchronization:** Align all camera timestamps
- **Exposure synchronization:** Match brightness across cameras

---

## Performance Considerations

### Bandwidth
```
RK3588 MIPI-CSI Bandwidth:
- CSI0 (4 lanes @ 2.5 Gbps/lane): 10 Gbps total
  - Road camera (2 lanes): ~5 Gbps
  - Wide camera (2 lanes): ~5 Gbps

DPHY (4 lanes @ 2.5 Gbps/lane): 10 Gbps per DPHY
  - Stereo left: 10 Gbps
  - Stereo right: 10 Gbps

USB 3.0: ~400 MB/s per port (sufficient for compressed video)
```

### Latency Budget (per camera)
```
Sensor exposure:     ~16-33ms (30-60 fps)
CSI transfer:        ~1-2ms
V4L2 dequeue:        ~0.5ms
RGA preprocessing:   ~1-2ms (hardware)
Total capture:       ~20-40ms
```

---

## Troubleshooting

### Common Issues

**1. Camera not detected**
```bash
# Check kernel messages
dmesg | grep -i "csi\|mipi\|camera"

# List V4L2 devices
v4l2-ctl --list-devices

# Check device tree
cat /sys/firmware/devicetree/base/mipi*/status
```

**2. Frame sync issues (stereo)**
```bash
# Verify frame timestamps are close
v4l2-ctl -d /dev/video2 --stream-mmap --stream-count=10
v4l2-ctl -d /dev/video3 --stream-mmap --stream-count=10

# Should see similar timestamps (< 1ms diff)
```

**3. Lane assignment problems**
```bash
# Check active lanes
cat /sys/class/video4linux/video*/name
cat /sys/class/video4linux/video*/dev

# Verify data lanes in dmesg
dmesg | grep "data-lanes"
```

---

## Integration with NagasPilot

### Current Implementation
- `/home/vcar/nagaspilot/system/camerad/cameras/` - Camera drivers
- `/home/vcar/nagaspilot/selfdrive/modeld/models/` - Vision models

### Recommended Updates
1. Update camerad to handle 6 cameras with proper lane configuration
2. Implement stereo camera synchronization checks
3. Add calibration parameter loading per camera
4. Integrate RGA preprocessing for all MIPI cameras
5. Use DMA zero-copy for CSI → RGA → RKNN pipeline

---

**Last Updated:** 2025-10-23
**Status:** Production camera configuration documented
**Next Steps:** Integrate lubancat V4L2 patterns for optimal performance
