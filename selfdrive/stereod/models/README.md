# Stereod Models (RK3588 NPU)

This directory contains RKNN models for stereod inference on RK3588 NPU.

---

## Available Models

### 1. Object Detection (YOLO) - Bounding Box
| File | Size | Task | NPU Cores | Est. TOPS |
|------|------|------|-----------|-----------|
| **yolov8n_rk3588.rknn** ✅ | 8.0 MB | Vehicle/object detection (bbox) | 0,1 | 0.5 |

**Classes:** COCO 80 classes (person, bicycle, car, motorcycle, truck, bus, etc.)
**Registry ID:** `stereo_yolo`

### 2. Road Segmentation
| File | Size | Task | NPU Cores | Est. TOPS |
|------|------|------|-----------|-----------|
| **pp_liteseg_rk3588.rknn** ✅ | 9.4 MB | Semantic road segmentation | 2 | 1.0 |

**Classes (19):** road, sidewalk, building, wall, fence, pole, traffic_light, traffic_sign, vegetation, terrain, sky, person, rider, car, truck, bus, train, motorcycle, bicycle

**Registry ID:** `stereo_seg`

**Purpose:**
- Drivable area detection
- Lane boundary estimation
- Road surface classification
- Obstacle-free path planning

### 3. License Plate Detection (Shared from modeld)
| File | Size | Task | NPU Cores | Est. TOPS |
|------|------|------|-----------|-----------|
| tiny_yolov4_license_plate.rknn | 14 MB | License plate detection | 2 | 0.3 |

**Location:** `selfdrive/modeld/models/tiny_yolov4_license_plate.rknn`
**Purpose:** OCR preprocessing for license plate recognition
**Note:** Shared across stereod and other daemons

---

## Model Configuration in Registry

```yaml
# stereod models in inference_registry.yaml

- id: stereo_yolo
  backend: rknn
  path: selfdrive/stereod/models/yolov8n_rk3588.rknn
  input_size: [640, 640]
  cores: "0,1"

- id: stereo_seg
  backend: rknn
  path: selfdrive/stereod/models/pp_liteseg_rk3588.rknn
  input_size: [512, 512]
  cores: "2"
```

---

## NPU Budget Allocation

**Total stereod NPU usage on RK3588:**
- YOLOv8n bbox: ~0.5 TOPS @ 20 Hz
- PP-LiteSeg seg: ~1.0 TOPS @ 15 Hz
- License plate (optional): ~0.3 TOPS @ 10 Hz
- **Total: ~1.8 TOPS** (within RK3588 6.0 TOPS budget) ✅

---

## Model Conversions

### YOLOv8n/s bbox (Converted Today: 2025-11-10)
```bash
# Source ONNX from Ultralytics
ONNX: /home/vcar/AXCL/models/external_sources/ultralytics/exported/yolov8n.onnx

# Converted with RKNN toolkit
Script: tools/rknn/convert_yolov8_bbox.py
Output: selfdrive/stereod/models/yolov8n_rk3588.rknn (8.0 MB)
Quantization: FP16 (no calibration data)
```

### PP-LiteSeg (Pre-existing)
```bash
# Already available from lubancat
Source: ~/lubancat/models_rk3588/pp_liteseg_rk3588.rknn
Size: 9.4 MB
Dataset: Cityscapes
Quantization: INT8
```

---

## Usage in stereod

### Environment Variables
```bash
export STEREO_YOLO_MODEL="$(pwd)/selfdrive/stereod/models/yolov8n_rk3588.rknn"
export STEREO_YOLO_FORMAT="yolov8"
export STEREO_SEG_MODEL="$(pwd)/selfdrive/stereod/models/pp_liteseg_rk3588.rknn"
```

### Python API
```python
from openpilot.common.inference import ModelRegistry, get_inference_client

# Load YOLO detection model
client = get_inference_client()
result = client.infer("stereo_yolo", frame)

# Load segmentation model
seg_result = client.infer("stereo_seg", frame)
```

---

## Model Pipeline in stereod

```
┌─────────────────────────────────────────────────────────┐
│                    Stereo Cameras                       │
│                  (Left + Right Views)                   │
└─────────────────┬───────────────────────────────────────┘
                  │
                  ▼
         ┌────────────────────┐
         │  Stereo Matching   │
         │   (OpenCV SGBM)    │
         └────────┬───────────┘
                  │
                  ▼
         ┌────────────────────┐
         │    Depth Map       │
         │   (disparity)      │
         └────────┬───────────┘
                  │
        ┌─────────┴──────────┐
        │                    │
        ▼                    ▼
┌──────────────┐    ┌──────────────────┐
│  YOLOv8n bbox│    │  PP-LiteSeg      │
│  (RK3588)    │    │  (RK3588)        │
│  Cores 0,1   │    │  Core 2          │
└──────┬───────┘    └────────┬─────────┘
       │                     │
       │  Bboxes             │  Segmentation
       │                     │  Masks
       └──────────┬──────────┘
                  │
                  ▼
         ┌────────────────────┐
         │  3D Projection     │
         │  (with depth map)  │
         └────────┬───────────┘
                  │
                  ▼
         ┌────────────────────┐
         │  SORT Tracking     │
         │  (temporal)        │
         └────────┬───────────┘
                  │
                  ▼
         ┌────────────────────┐
         │  stereoObjects     │
         │  (cereal msg)      │
         └────────────────────┘
```

---

## Key Design Decisions

1. **BBOX vs Segmentation YOLO**
   - Use bbox-only YOLO for object detection (faster)
   - Use separate PP-LiteSeg for road segmentation (better quality)
   - Avoids mixing detection + segmentation in one model

2. **NPU Core Allocation**
   - YOLOv8n on cores 0,1 (detection needs multi-core)
   - PP-LiteSeg on core 2 (segmentation single-core)
   - License plate on core 2 (low priority, shared)

3. **Quantization Strategy**
   - YOLOv8n: FP16 (better accuracy for vehicle detection)
   - PP-LiteSeg: INT8 (road seg tolerates quantization)

4. **Model Selection**
   - YOLOv8n nano for optimal efficiency
   - Provides best balance of speed and accuracy for real-time detection

---

## Testing & Validation

### Performance Targets
- YOLOv8n: 20 FPS @ 640×640
- PP-LiteSeg: 15 FPS @ 512×512
- Combined latency: <100ms
- NPU utilization: <60% of cores 0,1,2

### Quality Metrics
- Vehicle detection mAP: >0.75 (COCO)
- Road segmentation mIoU: >0.80 (Cityscapes)
- False positive rate: <5%
- Tracking stability: >90% IoU across frames

---

## References

- RKNN Toolkit: https://github.com/rockchip-linux/rknn-toolkit2
- YOLOv8 Docs: https://docs.ultralytics.com/
- PP-LiteSeg Paper: https://arxiv.org/abs/2204.02681
- Model Registry: `selfdrive/modeld/models/inference_registry.yaml`
- Conversion Scripts: `tools/rknn/convert_yolov8_bbox.py`
