# gridd - License Plate Detection Daemon

**Created:** 2025-11-10
**Purpose:** Per-vehicle license plate detection across all camera feeds

---

## Overview

`gridd` is a specialized daemon that subscribes to vehicle detections from multiple cameras (stereod, leftd, rightd), crops each vehicle region, runs license plate detection on AX650N NPU, and publishes enriched vehicle objects with license plate information.

---

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                    Message Bus (cereal)                         │
└─────────────────────────────────────────────────────────────────┘
         │                  │                  │
         │ stereodObjects   │ leftdObjects    │ rightdObjects
         ▼                  ▼                  ▼
┌─────────────────────────────────────────────────────────────────┐
│                          gridd                                   │
├─────────────────────────────────────────────────────────────────┤
│  1. Subscribe to vehicle detections from 3 cameras              │
│  2. For each detected vehicle (car/bike/truck):                 │
│     - Extract bbox coordinates                                  │
│     - Crop vehicle region from frame                            │
│     - Resize to 416×416                                         │
│     - Run license plate detection (AX650N)                      │
│     - Parse plate bbox + confidence                             │
│     - Transform coordinates back to original frame              │
│  3. Build griddObjects message with plate info per vehicle      │
│  4. Publish to message bus                                      │
└─────────────────────────────────────────────────────────────────┘
         │
         │ griddObjects
         ▼
┌─────────────────────────────────────────────────────────────────┐
│                    Downstream Consumers                          │
│  - UI (display plates on vehicles)                              │
│  - Logger (record plate detections)                             │
│  - Analytics (plate tracking over time)                         │
└─────────────────────────────────────────────────────────────────┘
```

---

## Model Specification

**Model:** `tiny_yolov4_license_plate_ax650n.axmodel`
- **Architecture:** Tiny YOLOv4
- **Input Size:** 416×416×3 (RGB)
- **Backend:** AX650N PCIe NPU (INT8 quantized)
- **Size:** 5.8 MB
- **TOPS:** ~0.6 TOPS @ 10 Hz (all 3 camera feeds)
- **Classes:** ["license_plate"]
- **Confidence Threshold:** 0.5
- **NMS Threshold:** 0.45

---

## Message Schema (cereal)

### Input: stereodObjects / leftdObjects / rightdObjects

```capnp
struct VehicleDetection {
  trackId @0 :UInt32;           # Unique vehicle ID
  bbox @1 :BoundingBox;          # Vehicle bbox in frame
  class @2 :Text;                # "car", "truck", "motorcycle", "bicycle"
  confidence @3 :Float32;        # Detection confidence
  distance @4 :Float32;          # Distance from camera (meters)
  velocity @5 :Velocity3D;       # Relative velocity
  cameraId @6 :Text;             # "stereo", "left", "right"
}

struct BoundingBox {
  x @0 :Float32;                 # Normalized [0-1]
  y @1 :Float32;
  w @2 :Float32;
  h @3 :Float32;
}
```

### Output: griddObjects

```capnp
struct GriddObject {
  trackId @0 :UInt32;            # Same as input vehicle trackId
  vehicleBbox @1 :BoundingBox;   # Original vehicle bbox
  vehicleClass @2 :Text;         # Vehicle type
  cameraId @3 :Text;             # Source camera

  # License plate detection
  licensePlate @4 :LicensePlate;
}

struct LicensePlate {
  detected @0 :Bool;             # Whether plate was found
  bbox @1 :BoundingBox;          # Plate bbox (relative to full frame)
  confidence @2 :Float32;        # Detection confidence

  # Optional OCR results (future)
  text @3 :Text;                 # Recognized plate text
  country @4 :Text;              # Detected country code
}
```

---

## Processing Pipeline

### 1. Vehicle Detection Collection
```python
def collect_vehicle_detections():
    vehicles = []

    # Stereo camera (forward)
    if sm.updated['stereodObjects']:
        for obj in sm['stereodObjects']:
            if obj.class in ['car', 'truck', 'motorcycle', 'bicycle']:
                vehicles.append({
                    'camera': 'stereo',
                    'trackId': obj.trackId,
                    'bbox': obj.bbox,
                    'class': obj.class,
                    'frame': stereo_frame
                })

    # Left blindspot
    if sm.updated['leftdObjects']:
        for obj in sm['leftdObjects']:
            if obj.class in ['car', 'truck', 'motorcycle', 'bicycle']:
                vehicles.append({
                    'camera': 'left',
                    'trackId': obj.trackId,
                    'bbox': obj.bbox,
                    'class': obj.class,
                    'frame': left_frame
                })

    # Right blindspot
    if sm.updated['rightdObjects']:
        for obj in sm['rightdObjects']:
            if obj.class in ['car', 'truck', 'motorcycle', 'bicycle']:
                vehicles.append({
                    'camera': 'right',
                    'trackId': obj.trackId,
                    'bbox': obj.bbox,
                    'class': obj.class,
                    'frame': right_frame
                })

    return vehicles
```

### 2. Vehicle Region Cropping
```python
def crop_vehicle_region(frame, bbox):
    """Crop vehicle bbox from frame and resize to 416×416."""
    h, w = frame.shape[:2]

    # Denormalize bbox
    x1 = int(bbox.x * w)
    y1 = int(bbox.y * h)
    x2 = int((bbox.x + bbox.w) * w)
    y2 = int((bbox.y + bbox.h) * h)

    # Clip to frame bounds
    x1, y1 = max(0, x1), max(0, y1)
    x2, y2 = min(w, x2), min(h, y2)

    # Crop and resize
    cropped = frame[y1:y2, x1:x2]
    resized = cv2.resize(cropped, (416, 416))

    return resized, (x1, y1, x2, y2)
```

### 3. License Plate Detection
```python
def detect_license_plate(crop_416x416, vehicle_crop_coords):
    """Run AXCL inference on cropped vehicle region."""
    # Preprocess
    input_tensor = preprocess_yolov4(crop_416x416)

    # Run inference on AX650N
    outputs = axcl_model.run(input_tensor)

    # Parse YOLOv4 outputs
    boxes, confs = parse_yolov4_output(outputs)

    # Filter by confidence
    plates = [box for box, conf in zip(boxes, confs) if conf >= 0.5]

    if not plates:
        return None

    # Take highest confidence plate
    best_plate = max(plates, key=lambda p: p.confidence)

    # Transform coordinates from crop space back to original frame
    plate_in_frame = transform_crop_to_frame(
        best_plate.bbox,
        vehicle_crop_coords
    )

    return {
        'bbox': plate_in_frame,
        'confidence': best_plate.confidence
    }
```

### 4. Message Publishing
```python
def publish_gridd_objects(vehicles_with_plates):
    """Publish griddObjects message."""
    msg = messaging.new_message('griddObjects', len(vehicles_with_plates))

    for idx, vehicle in enumerate(vehicles_with_plates):
        obj = msg.griddObjects[idx]
        obj.trackId = vehicle['trackId']
        obj.vehicleBbox = vehicle['bbox']
        obj.vehicleClass = vehicle['class']
        obj.cameraId = vehicle['camera']

        if vehicle['plate']:
            obj.licensePlate.detected = True
            obj.licensePlate.bbox = vehicle['plate']['bbox']
            obj.licensePlate.confidence = vehicle['plate']['confidence']
        else:
            obj.licensePlate.detected = False

    pm.send('griddObjects', msg)
```

---

## Performance Characteristics

### NPU Budget
- **Device:** AX650N PCIe accelerator
- **Usage:** ~0.6 TOPS (27% of 18 TOPS budget)
- **Breakdown:**
  - Base inference: 0.2 TOPS @ 10 Hz
  - 3 camera feeds: 0.2 × 3 = 0.6 TOPS
  - Per-vehicle processing: marginal (RGA crop + resize)

### Latency
- **Vehicle crop:** <1ms (RGA hardware accelerated)
- **Plate inference:** ~5ms per vehicle on AX650N
- **Post-processing:** <1ms (NMS, coordinate transform)
- **Total per vehicle:** ~6ms
- **Batch processing:** Up to 10 vehicles @ 10 Hz = 60ms total

### Throughput
- **Max vehicles per frame:** 10-15 (limited by NPU capacity)
- **Target FPS:** 10 Hz (sufficient for plate detection)
- **Cameras processed:** 3 simultaneously

---

## Integration Points

### 1. Vision IPC (Camera Frames)
```python
from cereal.visionipc import VisionIpcClient, VisionStreamType

# Connect to camera streams
stereo_client = VisionIpcClient("camerad", VisionStreamType.VISION_STREAM_ROAD, True)
left_client = VisionIpcClient("camerad", VisionStreamType.VISION_STREAM_LEFT, True)
right_client = VisionIpcClient("camerad", VisionStreamType.VISION_STREAM_RIGHT, True)
```

### 2. Message Bus (Vehicle Detections)
```python
from cereal import messaging

sm = messaging.SubMaster(['stereodObjects', 'leftdObjects', 'rightdObjects'])
pm = messaging.PubMaster(['griddObjects'])
```

### 3. AXCL Inference
```python
from openpilot.common.inference import get_inference_client

client = get_inference_client()
result = client.infer('license_plate', vehicle_crop)
```

---

## Configuration Parameters

### Runtime Params
- **EPGriddEnabled** (bool) - Master on/off switch
- **EPGriddConfidenceThreshold** (float) - Min confidence [0.3-0.8], default 0.5
- **EPGriddMaxVehiclesPerFrame** (int) - Limit processing [5-15], default 10
- **EPGriddProcessingFPS** (int) - Target FPS [5-15], default 10

### Model Config (inference_registry.yaml)
```yaml
- id: license_plate
  task: detection
  backend: axcl
  path: selfdrive/modeld/models/tiny_yolov4_license_plate_ax650n.axmodel
  input_size: [416, 416]
  priority: 3
  metadata:
    yolo_format: yolov4
    obj_threshold: 0.5
    nms_threshold: 0.45
    classes: ["license_plate"]
    runs_on_vehicle_crops: true
    subscribed_streams: ["stereodObjects", "leftdObjects", "rightdObjects"]
    publishes: "griddObjects"
```

---

## File Structure

```
selfdrive/gridd/
├── __init__.py              - Package exports
├── gridd.py                 - Main daemon entrypoint
├── controller.py            - Core processing logic
├── axcl_interface.py        - AX650N inference wrapper
└── rga_crop.py              - RGA hardware crop/resize

cereal/
├── log.capnp                - Add griddObjects message
└── messaging/               - Auto-generated bindings

selfdrive/modeld/models/
└── tiny_yolov4_license_plate_ax650n.axmodel  - License plate model
```

---

## Testing

### Unit Tests
```bash
pytest selfdrive/gridd/test_controller.py
pytest selfdrive/gridd/test_axcl_interface.py
```

### Integration Test
```bash
# Run gridd standalone with test data
python -m openpilot.selfdrive.gridd.gridd --test

# Full system test with route replay
tools/replay/replay --route <route> --gridd-enabled
```

### Performance Profiling
```bash
# NPU utilization
watch -n 1 'cat /sys/class/axcl/axcl0/utilization'

# Latency per vehicle
python -m openpilot.selfdrive.gridd.gridd --profile
```

---

## Deployment

### Launch Script Integration
Add to `launch_openpilot.sh`:
```bash
# License plate detection daemon
if [ "$EP_GRIDD_ENABLED" = "1" ]; then
  python -m openpilot.selfdrive.gridd.gridd &
fi
```

### Systemd Service
```ini
[Unit]
Description=EnhancedOpenPilot License Plate Detection
After=camerad.service stereod.service

[Service]
Type=simple
ExecStart=/usr/bin/python3 -m openpilot.selfdrive.gridd.gridd
Restart=always
User=comma

[Install]
WantedBy=multi-user.target
```

---

## Future Enhancements

1. **OCR Integration** - Add plate text recognition
2. **Regional Detection** - Country/region-specific plate formats
3. **Temporal Filtering** - Track plates across frames
4. **Privacy Mode** - Blur/anonymize plates in recordings
5. **Database Matching** - Match against known vehicles

---

**Status:** ✅ Architecture defined, ready for implementation
**Model:** ✅ Converted and tested (5.8 MB AXModel)
**NPU Budget:** ✅ Within limits (0.6/18.0 TOPS on AX650N)
