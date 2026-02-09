# Model Requirements for EnhancedOpenPilot ADAS System

**Date:** 2025-10-25
**Status:** Dual-accelerator architecture with optional AXCL

---

## Overview

EnhancedOpenPilot uses a **dual-accelerator architecture** where the system runs on the main RK3588 NPU by default, with optional AX-M1 PCIe accelerator for performance boost. The system degrades gracefully when the accelerator is not available.

### Design Principle:
- **Base system (RK3588 NPU only)**: Fully functional ADAS with 6.0 TOPS
- **With AX-M1 accelerator**: Significantly improved performance with ≈6 + 18 TOPS total (RK3588 + AXCL)
- **Graceful degradation**: System detects accelerator availability and adjusts workload accordingly

### Models Required:
1. **PP-LiteSeg** - Road segmentation (both RKNN and AXCL formats)
2. **YOLOv8n-seg** - Obstacle detection with segmentation (both formats)
3. **Depth-Anything-V2** - Monocular depth (AXCL only, for blindspot cameras)

---

## Accelerator Modes

### Mode 1: RK3588 NPU Only (Base System)

**Hardware:** RK3588 NPU (6.0 TOPS)

| Camera | Process | Model | Device | TOPS | FPS |
|--------|---------|-------|--------|------|-----|
| Stereo Left + Right | stereod | YOLOv8n-seg | RK3588 | 1.5 | 15 Hz |
| | | PP-LiteSeg | RK3588 | 1.0 | 15 Hz |
| Vision + Policy | modeld | supercombo | RK3588 | 3.5 | 20 Hz |
| **Total** | | | **6.0** | | |

**Features:**
- ✅ Stereo depth estimation
- ✅ Vehicle/obstacle detection
- ✅ Road segmentation
- ✅ Multi-object tracking
- ❌ No blindspot cameras (left/right rear)
- ❌ Lower FPS (15 Hz vs 20 Hz)

### Mode 2: RK3588 + AX-M1 Accelerator (Enhanced)

**Hardware:** RK3588 NPU (6.0 TOPS) + AX-M1 PCIe (~18 TOPS)

| Camera | Process | Model | Device | TOPS | FPS |
|--------|---------|-------|--------|------|-----|
| Stereo Left | stereod | YOLOv8n-seg | RK3588 | 1.5 | 15 Hz |
| | | PP-LiteSeg | RK3588 | 1.0 | 15 Hz |
| Stereo Right | stereod | YOLOv8n-seg | AX-M1 | 1.5 | 20 Hz |
| | | PP-LiteSeg | AX-M1 | 1.0 | 20 Hz |
| Left Blindspot | leftd | YOLOv8n-seg | AX-M1 | 1.5 | 20 Hz |
| | | Depth-Anything-V2 | AX-M1 | 1.0 | 20 Hz |
| Right Blindspot | rightd | YOLOv8n-seg | AX-M1 | 1.5 | 20 Hz |
| | | Depth-Anything-V2 | AX-M1 | 1.0 | 20 Hz |
| Vision + Policy | modeld | supercombo | RK3588 | 3.5 | 20 Hz |
| **Total** | | | **RK: 6.0, AX: 7.5** | | |

**Features:**
- ✅ Full 4-camera coverage (360° awareness)
- ✅ Higher FPS (20 Hz for most models)
- ✅ Parallel processing (stereo left + right simultaneously)
- ✅ Blindspot monitoring (left/right rear cameras)
- ✅ Better latency (<50ms per frame)

### Automatic Fallback Logic

```python
# selfdrive/stereod/stereod.py

def detect_accelerator():
  """Check if AX-M1 PCIe accelerator is available."""
  try:
    from pyaxengine import InferenceSession
    session = InferenceSession("dummy", providers=["AXCLRTExecutionProvider"])
    return True
  except:
    return False

# At startup
has_accelerator = detect_accelerator()

if has_accelerator:
  # Load AXCL models for stereo right + blindspot cameras
  logger.info("AX-M1 accelerator detected: enabling enhanced mode")
  enable_blindspot_cameras()
  enable_parallel_stereo()
else:
  # Use RK3588 NPU only
  logger.info("No accelerator detected: running in base mode")
  disable_blindspot_cameras()
  use_single_stereo_camera()
```

---

## 1. PP-LiteSeg Road Segmentation

### Purpose:
Replace geometric fallback (lower 60% of frame) with semantic road segmentation for accurate ground detection.

### Model Specifications:

**Architecture:** PP-LiteSeg (PaddleSeg)
**Input:** 1280×720 RGB image (left camera)
**Output:** 1280×720 segmentation mask (3 classes)

**Classes:**
```python
0: background  # Non-road (sidewalk, grass, buildings)
1: road        # Drivable road surface
2: lane        # Lane markings (white/yellow lines)
```

**Performance Requirements:**
- **Inference time:** < 30ms on RK3588 NPU
- **NPU usage:** ~1.0 TOPS (leaves room for other models)
- **Accuracy:** > 90% mIoU on Thai road conditions

### Training Dataset:

**Recommended:** Cityscapes + Thai augmentation

**Thai-specific requirements:**
- Wet roads (rainy season)
- Faded/missing lane markings
- Dirt/unpaved transitions
- Market streets with irregular surfaces
- Construction zones
- Rural roads

**Data collection:**
- 10,000+ labeled frames from Thai roads
- Multiple lighting conditions (day, night, dusk)
- Various weather (dry, wet, heavy rain)
- Urban + rural + highway

### Model Conversion:

**Step 1: Train in PaddleSeg (x86_64 PC)**
```bash
# Clone PaddleSeg
git clone https://github.com/PaddlePaddle/PaddleSeg.git
cd PaddleSeg

# Train PP-LiteSeg on Cityscapes + Thai dataset
python tools/train.py \
    --config configs/pp_liteseg/pp_liteseg_stdc1_cityscapes_1024x512_scale0.5_160k.yml \
    --save_dir output/pp_liteseg_thai \
    --num_workers 8

# Export to ONNX
python tools/export.py \
    --config configs/pp_liteseg/pp_liteseg_stdc1_cityscapes_1024x512_scale0.5_160k.yml \
    --model_path output/pp_liteseg_thai/best_model/model.pdparams \
    --save_dir output/pp_liteseg_thai/onnx \
    --input_shape 1 3 720 1280
```

**Step 2: Convert ONNX → RKNN (x86_64 PC with RKNN Toolkit 2)**
```bash
# Use conversion script from lubancat
cd /home/vcar/lubancat/lubancat_ai_manual_code/example/ppseg/python

python3 convert.py \
    /path/to/pp_liteseg_thai.onnx \
    rk3588 \
    i8 \
    /path/to/output/pp_liteseg_rk3588.rknn
```

**Step 3: Deploy to EnhancedOpenPilot**
```bash
# Copy RKNN model to project
cp pp_liteseg_rk3588.rknn /home/vcar/eop/selfdrive/modeld/models/

# Create publisher daemon
# (Similar to modeld.py but for segmentation)
```

### Integration Code:

**Create:** `selfdrive/segsegd/segsegd.py`
```python
#!/usr/bin/env python3
"""Road segmentation daemon using PP-LiteSeg RKNN."""

from openpilot.cereal import messaging, log
from openpilot.selfdrive.modeld.vision.rknn_runner import RKNNRunner

class SegSegD:
  def __init__(self):
    self.model = RKNNRunner(
      model_path='/home/vcar/eop/selfdrive/modeld/models/pp_liteseg_rk3588.rknn',
      input_shape=(1, 3, 720, 1280)
    )
    self.pm = messaging.PubMaster(['roadSegmentation'])
    self.sm = messaging.SubMaster(['leftCameraFrame'])

  def run(self):
    while True:
      left_frame = self.sm.recv('leftCameraFrame')

      # Run segmentation
      seg_output = self.model.run(left_frame.image)
      seg_mask = seg_output.argmax(axis=1)  # Get class labels

      # Publish
      msg = messaging.new_message('roadSegmentation')
      msg.roadSegmentation.mask = seg_mask.tobytes()
      msg.roadSegmentation.shape = [720, 1280]
      self.pm.send('roadSegmentation', msg)

if __name__ == '__main__':
  SegSegD().run()
```

**Update stereod.py:**
```python
# In __init__:
self.seg_sock = messaging.sub_sock("roadSegmentation")

# In run() loop:
seg_msg = messaging.recv_one_or_none(self.seg_sock)
if seg_msg:
    seg_mask = np.frombuffer(seg_msg.roadSegmentation.mask, dtype=np.uint8)
    seg_mask = seg_mask.reshape(seg_msg.roadSegmentation.shape)
else:
    seg_mask = None  # Fallback to geometric

ground_mask, metadata = self._compute_ground(xyz_map, seg_mask, ...)
```

### Cereal Schema Addition:

```capnp
# cereal/log.capnp

struct RoadSegmentation @0x... {
  timestamp @0 :UInt64;
  mask @1 :Data;           # Flattened uint8 class labels (0=bg, 1=road, 2=lane)
  shape @2 :List(UInt16);  # [height, width]
  confidence @3 :Float32;  # Overall confidence
}
```

---

## 2. YOLOv8-Segmentation for Thai Obstacles

### Purpose:
Detect and segment Thailand-specific obstacles for exclusion from ground and object tracking.

### Model Specifications:

**Architecture:** YOLOv8n-seg (nano, fastest)
**Input:** 640×640 RGB image (resized from 1280×720)
**Output:** Bounding boxes + segmentation masks

**Classes (18 total):**

**COCO Standard (10):**
```python
0: person        # Pedestrian, cyclist
1: bicycle       # Bicycle
2: car           # Car, sedan
3: motorcycle    # Motorcycle, scooter
4: bus           # Bus
7: truck         # Truck, pickup
15: cat          # Cat
16: dog          # Dog (very common in Thailand!)
19: cow          # Cow (rural areas)
20: elephant     # Elephant (tourist areas, rare but critical)
```

**Thailand Custom (8):**
```python
80: tuk-tuk      # 3-wheeled taxi (unique to Thailand)
81: food-cart    # Street vendor cart
82: traffic-cone # Construction cone
83: barrier      # Road barrier, barricade
84: tire         # Tire debris or barrier
85: branch       # Tree branches, flood debris
86: water        # Standing water, puddle (large areas)
87: person-on-bike  # Person riding motorcycle/bicycle (combined class)
```

**Performance Requirements:**
- **Inference time:** < 10ms on RK3588 NPU
- **NPU usage:** ~1.5 TOPS
- **Accuracy:** > 75% mAP@0.5 on Thai dataset

### Training Dataset:

**Required data:**
- **20,000+ labeled images** from Thai roads
- **Urban:** Bangkok, Chiang Mai, Phuket traffic
- **Rural:** Villages, agricultural areas (cows, buffalo)
- **Highway:** Toll roads, bridges
- **Weather:** Dry, wet, heavy rain, flooding
- **Time:** Day, night, dawn/dusk

**Label sources:**
- Manual annotation (Roboflow, CVAT)
- Semi-automatic: Use existing COCO model for bootstrap
- Crowdsourcing: Thai drivers label dashcam footage

**Critical scenarios:**
- Tuk-tuks in traffic (very common, unique shape)
- Dogs on/near road (hazard in rural/suburban areas)
- Cows/buffalo on road (rural highways)
- Food carts blocking lanes (urban)
- Motorcycles with families (3-4 people on one bike)
- Flooded roads with debris

### Model Training:

**Step 1: Prepare Dataset**
```bash
# Download YOLOv8 segmentation
pip install ultralytics

# Organize dataset
dataset/
├── images/
│   ├── train/
│   ├── val/
│   └── test/
└── labels/
    ├── train/  # YOLO format: class x_center y_center width height [polygon points]
    ├── val/
    └── test/

# Create data.yaml
classes:
  0: person
  1: bicycle
  2: car
  3: motorcycle
  4: bus
  7: truck
  15: cat
  16: dog
  19: cow
  20: elephant
  80: tuk-tuk
  81: food-cart
  82: traffic-cone
  83: barrier
  84: tire
  85: branch
  86: water
  87: person-on-bike
```

**Step 2: Train YOLOv8n-seg (x86_64 PC with GPU)**
```bash
# Fine-tune from COCO pretrained
from ultralytics import YOLO

# Load pretrained model
model = YOLO('yolov8n-seg.pt')

# Train on Thai dataset
model.train(
    data='thai_obstacles.yaml',
    epochs=100,
    imgsz=640,
    batch=16,
    device=0,  # GPU
    project='thai_yolo',
    name='yolov8n_seg_thai',
    patience=20,
    augment=True
)

# Export to ONNX
model.export(format='onnx', simplify=True)
```

**Step 3: Convert ONNX → RKNN (x86_64 PC)**
```bash
# Use RKNN Toolkit 2
python3 tools/rknn/convert_yolov8_seg.py \
    --onnx yolov8n-seg-thai.onnx \
    --platform rk3588 \
    --quantize i8 \
    --output yolov8n_seg_thai_rk3588.rknn
```

**Step 4: Deploy to EnhancedOpenPilot**
```bash
# Copy to models directory
cp yolov8n_seg_thai_rk3588.rknn /home/vcar/eop/selfdrive/modeld/models/

# Update stereod config
export STEREO_YOLO_MODEL="/home/vcar/eop/selfdrive/modeld/models/yolov8n_seg_thai_rk3588.rknn"
export STEREO_YOLO_FORMAT="yolov8"
```

### Integration (Already in Code):

Stereod already supports YOLO segmentation:
- **File:** `selfdrive/modeld/vision/yolo_rknn.py`
- **Usage:** Loads model, runs inference, parses masks
- **Output:** Bounding boxes + segmentation masks per object

Just need to replace model file and update class IDs in `stereod.py`.

---

## 3. Model Performance Budget

### RK3588 NPU Allocation (6.0 TOPS total):

| Component | Model | TOPS | FPS | Status |
|-----------|-------|------|-----|--------|
| **modeld** | Vision + Policy | 3.5 | 20 Hz | ✅ Deployed |
| **driverd** | Driver Monitor | 0.0 | 10 Hz | ✅ PCIe accelerator |
| **stereod** | YOLOv8n-seg | 1.5 | 15 Hz | ⏳ Need retrain |
| **segsegd** | PP-LiteSeg | 1.0 | 15 Hz | ⏳ Need model |
| **Total** | | **6.0** | | **Perfect fit** ✅ |

### Timing Budget (66ms @ 15 Hz):

| Operation | Current | With Models | Budget |
|-----------|---------|-------------|--------|
| Stereo matching | 25ms | 25ms | ✅ |
| YOLO (placeholder) | 8ms | 8ms | ✅ |
| PP-LiteSeg (NEW) | 0ms | 20ms | ⏳ |
| Ground computation | 2ms | 2ms | ✅ |
| Object detection | 2ms | 2ms | ✅ |
| **Total** | **37ms** | **57ms** | **86% (good)** ✅ |

---

## 4. Testing Plan

### PP-LiteSeg Testing:

**Accuracy Tests:**
```bash
# Evaluate on Thai validation set
python tools/val.py \
    --config configs/pp_liteseg/thai_config.yml \
    --model_path pp_liteseg_rk3588.rknn

# Target metrics:
# - mIoU (road class): > 92%
# - mIoU (lane class): > 85%
# - Inference time: < 30ms
```

**Real-world scenarios:**
- Wet road (reflection, water)
- Faded lane markings
- Construction zones (partial road)
- Rural dirt transitions
- Night driving (low light)

### YOLO Testing:

**Accuracy Tests:**
```bash
# Evaluate on Thai test set
from ultralytics import YOLO
model = YOLO('yolov8n_seg_thai_rk3588.rknn')
metrics = model.val(data='thai_obstacles.yaml')

# Target metrics:
# - mAP@0.5 (all classes): > 75%
# - mAP@0.5 (critical: person, dog, cow): > 85%
# - Inference time: < 10ms
```

**Critical scenarios:**
- Tuk-tuk detection at 10-30m
- Dog on road at 5-20m
- Cow/buffalo at 10-40m (large, slow)
- Motorcycle with multiple people
- Food cart partially blocking lane

---

## 5. Current Workarounds (Until Models Ready)

### Ground Detection:
```python
# Geometric fallback (currently used)
if seg_mask is None:
    road_mask = np.zeros((H, W), dtype=bool)
    road_mask[int(H * 0.4):, :] = True  # Lower 60% of frame
```

**Limitations:**
- Doesn't adapt to road curvature
- Includes non-road areas in straight view
- Misses road on hills/slopes

**Accuracy:** ~70% (acceptable for testing)

### Obstacle Detection:
```python
# Voxel-only detection (currently used)
# Detects unknown obstacles but can't classify
# Misses flat obstacles (motorcycles lying down, etc.)
```

**Limitations:**
- No semantic classification (can't distinguish dog from debris)
- Misses small/thin objects (poles, wires)
- False positives from shadows

**Accuracy:** ~60% recall (misses many obstacles)

---

## 6. Deployment Checklist

### PP-LiteSeg:
- [ ] Collect 10,000+ Thai road images
- [ ] Annotate road/lane/background
- [ ] Train PP-LiteSeg on dataset
- [ ] Convert ONNX → RKNN
- [ ] Test inference time < 30ms
- [ ] Validate accuracy > 90% mIoU
- [ ] Create segsegd daemon
- [ ] Add roadSegmentation cereal message
- [ ] Integrate into stereod
- [ ] Test on real hardware

### YOLOv8-seg:
- [ ] Collect 20,000+ Thai obstacle images
- [ ] Annotate 18 classes with segmentation
- [ ] Train YOLOv8n-seg
- [ ] Convert ONNX → RKNN
- [ ] Test inference time < 10ms
- [ ] Validate mAP > 75%
- [ ] Replace placeholder TACO model
- [ ] Update class IDs in stereod
- [ ] Test critical scenarios
- [ ] Validate on real hardware

---

## Summary

**Current Status:**
- ✅ Stereod infrastructure ready
- ✅ YOLO integration code complete
- ⏳ Models not yet trained/converted

**Estimated Effort:**
- PP-LiteSeg: 2-3 weeks (data collection + training + conversion)
- YOLOv8-seg: 4-6 weeks (data collection + annotation + training + conversion)

**Bottleneck:** Data collection and annotation (labor-intensive)

**Recommendation:** Start with small pilot dataset (1,000 images) for each model, validate pipeline, then scale up.

**Next Steps:**
1. Collect initial 1,000 Thai road images
2. Annotate 500 for PP-LiteSeg, 500 for YOLO
3. Train pilot models
4. Measure performance
5. Scale up if results promising
