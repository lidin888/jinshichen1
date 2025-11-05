# `selfdrive/stereod`

Stereo camera daemon for multi-object tracking with road surface segmentation. Combines stereo depth estimation with neural network inference (YOLOv8n-seg + PP-LiteSeg) for accurate 3D positioning of vehicles, potholes, and drivable areas.

## Overview

The daemon pulls frames from the stereo camera pair, computes depth via stereo matching, runs segmentation models on the left camera, projects detections to 3D using depth maps, and performs temporal tracking with stable object IDs.

## Architecture (Enhanced - 2025-10-24)

```
Left + Right Cameras → Stereo Matching → Depth Map (XYZ)
                                              ║
Left Rectified → YOLOv8n-seg → Objects (masks)╣
Left Rectified → PP-LiteSeg → Road masks      ║
                                              ║
                         3D Projection ←──────╝
                              │
                    Temporal Tracking (SORT)
                              │
                    stereoObjects
```

**NPU Budget:** 2.5 TOPS (YOLOv8n-seg 1.5 + PP-LiteSeg 1.0) @ 15 Hz

## Modules

* `stereod.py` (was `daemon.py`) – Main process. Handles camera capture, rectification, stereo matching, YOLO segmentation, PP-LiteSeg inference, 3D projection, temporal tracking, and publishing `stereoObjects` + depth stream.
* `voxel.py` – Voxel clustering for unknown obstacles from depth map (fallback when no model detections).
* `DESIGN.md` – Detailed architecture, NPU budget analysis, and implementation plan.

## Models

### YOLOv8n-seg (Instance Segmentation)
- **Purpose:** Detect vehicles, potholes, and hazards with pixel-precise masks
- **Output:** Bounding boxes + segmentation masks for each object
- **Classes:** car, truck, bus, motorcycle, bicycle, person, pothole, bump, crack
- **NPU Cost:** 1.5 TOPS @ 15 Hz
- **Model:** `yolov8n_seg_rk3588.rknn` (available in ~/lubancat)

### PP-LiteSeg (Semantic Segmentation)
- **Purpose:** Continuous road/lane surface segmentation
- **Output:** Per-pixel class labels (road, lane, background)
- **NPU Cost:** 1.0 TOPS @ 15 Hz
- **Model:** Requires ONNX → RKNN conversion on x86_64 PC

## Configuration

Set environment variables before launching:

```bash
# Enable YOLOv8n-seg
export STEREO_YOLO_MODEL="/home/vcar/lubancat/.../yolov8n_seg_rk3588.rknn"
export STEREO_YOLO_FORMAT="yolov8"
export STEREO_YOLO_INPUT="640x640"
export STEREO_YOLO_CONF="0.25"
export STEREO_YOLO_NMS="0.45"

# Enable PP-LiteSeg (optional, after conversion)
export STEREO_PPLITESEG_MODEL="/path/to/pp_liteseg_rk3588.rknn"
export STEREO_PPLITESEG_INPUT="512x512"

# Reference camera (left or right)
export STEREO_REFERENCE_CAMERA="left"  # default

# Stereo matching parameters (existing)
export STEREO_MATCHER="SGBM"  # or "BM"
export STEREO_NUM_DISPARITIES="160"
export STEREO_BLOCK_SIZE="5"
export STEREO_DOWNSCALE="2"
```

## Features

### 3D Object Detection
- Detects vehicles and hazards with precise 3D positions (X, Y, Z)
- Uses segmentation masks for accurate depth estimation (median of mask pixels)
- Separates overlapping objects (e.g., bike next to car)

### Temporal Tracking
- SORT (Simple Online Realtime Tracking) on CPU
- Stable trackIds across frames
- Velocity estimation for vehicles
- Separate trackers for vehicles and hazards

### Road Surface Segmentation
- Semantic segmentation via PP-LiteSeg
- 3D drivable area polygons using depth map
- Lane line detection with 3D coordinates

### Object Classification
- Automatic classification by 3D properties:
  - Height > 1m → Vehicle
  - Ground-level blob → Pothole/hazard
  - Shape analysis for hazard type (circular vs linear)

### Health Monitoring & Fail-safes
- `stereod` now watches the frame generators and automatically reinitializes either camera if capture stops or returns errors.
- Cooldown between restart attempts can be tuned with `STEREO_RESTART_COOLDOWN_SEC` (default 1.0 s) to avoid busy looping on persistent hardware faults.
- Health flags are published via `Params`:
  - `StereoLeftCameraReady` – `true` when the left camera stream is healthy.
  - `StereoRightCameraReady` – `true` when the right camera stream is healthy.
- When both streams are unhealthy the daemon backs off (`sleep`) until a restart succeeds, preventing tight CPU loops.

## Output Messages

### stereoObjects
Published on `stereoObjects` topic:
- `objects` – All tracked objects with 3D position, velocity, trackId
- `vehicleObjects` – Filtered vehicles only
- `hazardObjects` – Filtered potholes/hazards only
- `freeSpacePolygon` – Drivable area boundary
- `roadSurfaceMask` – PP-LiteSeg output (optional)

Each `CameraObject` includes:
- `trackId` – Stable temporal ID
- `dRel` – Distance (meters)
- `yRel` – Lateral position (meters)
- `vRel` – Relative velocity (m/s)
- `prob` – Detection confidence
- `mask` – Segmentation mask (compressed)
- `objectType` – Enum: vehicle, pothole, bump, crack, unknown

## Integration

- **trackd** – Consumes `stereoObjects` for multi-object fusion
- **pathd** – Uses hazard detections for speed planning
- **laterald** – Uses drivable area for path planning
- **Remote operators** – Early warnings via `remoteDriveStick`

## Development

See `DESIGN.md` for:
- Detailed architecture diagrams
- NPU budget analysis
- Implementation phases
- Model conversion instructions
- Testing strategy

## References

- YOLO detector: `selfdrive/modeld/vision/yolo_rknn.py`
- Lubancat examples: `~/lubancat/lubancat_ai_manual_code/example/`
- RKNN conversion: `tools/rknn/convert_models.py`
