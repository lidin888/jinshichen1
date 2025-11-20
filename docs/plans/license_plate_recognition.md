# License Plate Recognition (LPR) Integration Plan

**Date:** 2025-10-25
**Status:** Planning phase - Multi-accelerator LPR pipeline for road cameras

---

## Overview

Add **License Plate Detection + Recognition (LPR)** to EnhancedPilot camera pipeline for:
- Vehicle identification
- Traffic law enforcement integration
- Parking management
- Security and theft prevention

---

## Two-Stage Pipeline

### Stage 1: License Plate Detection
**Goal:** Find bounding boxes of license plates in camera frames

**Models Available:**
1. **Hailo - tiny_yolov4_license_plates** (Recommended)
   - Architecture: Tiny-YOLOv4
   - Input: 416x416 RGB
   - Output: Bounding boxes for detected plates
   - Accuracy: 73.45 mAP
   - Format: `.hef` (Hailo-only)
   - Location: `~/hailo/hailo_model_zoo/hailo_models/license_plate_detection/`
   - Download: https://hailo-model-zoo.s3.eu-west-2.amazonaws.com/HailoNets/LPR/lp_detector/tiny_yolov4_license_plates/hailo10h/2025-09-17/tiny_yolov4_license_plates.hef

2. **YOLO-based fallback**
   - Use existing YOLOv8n-seg trained on COCO "license plate" class
   - OR train custom YOLOv8 specifically for Thai license plates
   - Formats: RKNN / AXCL / Hailo (all available)

### Stage 2: License Plate Recognition (Character Reading)
**Goal:** Read text from detected plate crops

**Models Available:**
1. **RKNN - LPRNet** (Primary)
   - Architecture: LPRNet
   - Input: Cropped plate image (varies by plate aspect ratio)
   - Output: Text string (characters + numbers)
   - Format: `.rknn` (RK3588 NPU)
   - Location: `~/lubancat/rknn_model_zoo/examples/LPRNet/`
   - ONNX: https://ftrg.zbox.filez.com/v2/delivery/data/95f00b0fc900458ba134f8b180b3f7a1/examples/LPRNet/lprnet.onnx

2. **Hailo - LPRNet** (Alternative)
   - Same architecture, different format
   - Format: `.hef` (Hailo-only)
   - Location: `~/hailo/hailo_model_zoo/hailo_models/license_plate_recognition/`

3. **PP-OCR** (Fallback)
   - General-purpose OCR from PaddlePaddle
   - Already available in Lubancat examples
   - Format: RKNN
   - More flexible but slower than LPRNet

---

## Architecture Options

### Option 1: Hailo Detection + RKNN Recognition (Recommended)
```
Camera Frame (1920x1080)
  ↓
[Hailo NPU] tiny_yolov4_license_plates → Plate bounding boxes
  ↓
Crop plate regions → List of plate images
  ↓
[RK3588 NPU] LPRNet (batch) → Plate text strings
  ↓
Output: List of (bbox, text, confidence)
```

**Pros:**
- Hailo NPU optimized for detection (fast)
- RK3588 NPU available for recognition (already have headroom)
- Best performance/accuracy

**Cons:**
- Requires Hailo accelerator
- Two different accelerators in pipeline

### Option 2: AXCL Detection + RKNN Recognition
```
Camera Frame (1920x1080)
  ↓
[AX-M1 NPU] YOLOv8-based LPD → Plate bounding boxes
  ↓
Crop plate regions → List of plate images
  ↓
[RK3588 NPU] LPRNet (batch) → Plate text strings
  ↓
Output: List of (bbox, text, confidence)
```

**Pros:**
- Uses existing YOLOv8 infrastructure
- AX-M1 has tons of headroom (16+ TOPS free)
- Easier to integrate with existing camera pipeline

**Cons:**
- Need to train/fine-tune YOLOv8 for license plates
- Less accurate than Hailo's dedicated model

### Option 3: Full RKNN Pipeline (Fallback)
```
Camera Frame (1920x1080)
  ↓
[RK3588 NPU] YOLOv8 LPD → Plate bounding boxes
  ↓
Crop plate regions → List of plate images
  ↓
[RK3588 NPU] LPRNet (batch) → Plate text strings
  ↓
Output: List of (bbox, text, confidence)
```

**Pros:**
- Single accelerator (simpler)
- Works without AXCL/Hailo

**Cons:**
- RK3588 NPU has limited headroom (2.5 TOPS)
- May impact modeld performance

---

## Integration Points

### 1. Add to stereod (Front Stereo Cameras)
**Use Case:** Read plates of vehicles ahead, oncoming traffic

```python
# selfdrive/stereod/stereod.py

def process_frame(left_frame, right_frame):
    # Existing processing
    vehicle_detections = yolo_detector.infer(left_frame)
    road_segmentation = ppliteseg.infer(left_frame)

    # NEW: License plate detection + recognition
    plate_detections = lpr_pipeline.detect_and_recognize(left_frame)

    # Publish to cereal
    msg = messaging.new_message('stereoObjects')
    for plate in plate_detections:
        obj = msg.stereoObjects.objects.add()
        obj.type = 'license_plate'
        obj.bbox = plate['bbox']
        obj.text = plate['text']
        obj.confidence = plate['confidence']
```

### 2. Add to sided (Blindspot Rear Cameras)
**Use Case:** Read plates of vehicles passing/behind

```python
# selfdrive/leftd/leftd.py
# selfdrive/rightd/rightd.py

def process_frame(frame):
    # Existing processing
    vehicle_detections = yolo_detector.infer(frame)
    depth_map = depth_estimator.infer(frame)

    # NEW: License plate detection + recognition
    plate_detections = lpr_pipeline.detect_and_recognize(frame)

    # Publish to cereal
    msg = messaging.new_message('rearLeftObjects')  # or 'rearRightObjects'
    for plate in plate_detections:
        obj = msg.rearLeftObjects.objects.add()
        obj.type = 'license_plate'
        obj.bbox = plate['bbox']
        obj.text = plate['text']
        obj.confidence = plate['confidence']
```

---

## Implementation Plan

### Phase 1: Model Collection & Conversion ⏳

#### 1.1 Download Models
```bash
# Hailo LPD
cd ~/hailo/hailo_model_zoo/hailo_models/license_plate_detection
# Download tiny_yolov4_license_plates.hef from S3

# RKNN LPRNet
cd ~/lubancat/rknn_model_zoo/examples/LPRNet/model
./download_model.sh  # Downloads lprnet.onnx
```

#### 1.2 Convert to All Formats
```bash
# LPRNet ONNX → RKNN
cd ~/lubancat/rknn_model_zoo/examples/LPRNet/python
python convert.py ../model/lprnet.onnx rk3588
# Output: lprnet.rknn

# LPRNet ONNX → AXModel (optional, for backup)
cd /home/vcar/eop/tools/axcl
./convert_lprnet_to_axmodel.sh lprnet.onnx lprnet_ax650.axmodel

# LPRNet ONNX → Hailo (optional, for backup)
# Use Hailo Dataflow Compiler
```

#### 1.3 Copy Models to Repository
```bash
mkdir -p /home/vcar/eop/selfdrive/lprd/models

# Detection models
cp ~/hailo/.../tiny_yolov4_license_plates.hef \
   /home/vcar/eop/selfdrive/lprd/models/

# Recognition models
cp ~/lubancat/rknn_model_zoo/examples/LPRNet/model/lprnet.rknn \
   /home/vcar/eop/selfdrive/lprd/models/
```

### Phase 2: Create Wrappers 🔧

#### 2.1 License Plate Detection Wrappers
```bash
# Create detection wrappers for all accelerators
selfdrive/modeld/vision/lp_detector_hailo.py   # Hailo tiny_yolov4
selfdrive/modeld/vision/lp_detector_yolo.py    # YOLOv8-based (RKNN/AXCL)
```

**Example: lp_detector_hailo.py**
```python
from dataclasses import dataclass
import numpy as np

@dataclass
class PlateDetection:
    bbox: tuple[int, int, int, int]  # x1, y1, x2, y2
    confidence: float

class LicensePlateDetectorHailo:
    def __init__(self, model_path: str):
        # Load Hailo model
        from hailo_platform import (HEF, VDevice, HailoStreamInterface,
                                      InferVStreams, ConfigureParams)
        self.hef = HEF(model_path)
        # ... setup inference

    def detect(self, frame_bgr: np.ndarray) -> list[PlateDetection]:
        # Run detection
        # Return list of bounding boxes
        pass
```

#### 2.2 License Plate Recognition Wrappers
```bash
# Create recognition wrappers
selfdrive/modeld/vision/lp_recognizer_rknn.py    # LPRNet on RKNN
selfdrive/modeld/vision/lp_recognizer_axcl.py    # LPRNet on AXCL (optional)
selfdrive/modeld/vision/lp_recognizer_hailo.py   # LPRNet on Hailo (optional)
```

**Example: lp_recognizer_rknn.py**
```python
import numpy as np
from rknnlite.api import RKNNLite

class LicensePlateRecognizerRKNN:
    # Chinese license plate characters
    CHARS = "0123456789ABCDEFGHJKLMNPQRSTUVWXYZ京沪津渝冀晋蒙辽吉黑苏浙皖闽赣鲁豫鄂湘粤桂琼川贵云藏陕甘青宁新"

    def __init__(self, model_path: str):
        self.rknn = RKNNLite()
        self.rknn.load_rknn(model_path)
        self.rknn.init_runtime()

    def recognize(self, plate_crops: list[np.ndarray]) -> list[str]:
        """Batch recognition of license plate crops."""
        # Preprocess crops
        # Run batch inference
        # Decode CTC output to text
        pass
```

#### 2.3 Unified LPR Pipeline
```bash
# Create high-level pipeline
selfdrive/lprd/lpr_pipeline.py
```

**Example: lpr_pipeline.py**
```python
from typing import NamedTuple
import numpy as np

class LPRResult(NamedTuple):
    bbox: tuple[int, int, int, int]
    text: str
    confidence: float

class LPRPipeline:
    """Two-stage license plate detection + recognition."""

    def __init__(self, detector, recognizer):
        self.detector = detector
        self.recognizer = recognizer

    def process(self, frame_bgr: np.ndarray) -> list[LPRResult]:
        """Detect plates and recognize text in one call."""
        # Stage 1: Detection
        plate_dets = self.detector.detect(frame_bgr)

        if not plate_dets:
            return []

        # Crop plate regions
        plate_crops = []
        for det in plate_dets:
            x1, y1, x2, y2 = det.bbox
            crop = frame_bgr[y1:y2, x1:x2]
            plate_crops.append(crop)

        # Stage 2: Recognition (batch)
        texts = self.recognizer.recognize(plate_crops)

        # Combine results
        results = []
        for det, text in zip(plate_dets, texts):
            results.append(LPRResult(
                bbox=det.bbox,
                text=text,
                confidence=det.confidence
            ))

        return results
```

### Phase 3: Update Cereal Schema 📝

```capnp
# cereal/log.capnp

struct LicensePlateData {
  bbox @0 :List(Float32);      # [x1, y1, x2, y2] normalized
  text @1 :Text;                # "ABC123" or Thai characters
  confidence @2 :Float32;       # Detection confidence
  recognitionConfidence @3 :Float32;  # OCR confidence
}

struct StereoObjects {
  # ... existing fields ...
  licensePlates @10 :List(LicensePlateData);
}

struct RearLeftObjects {
  # ... existing fields ...
  licensePlates @10 :List(LicensePlateData);
}

struct RearRightObjects {
  # ... existing fields ...
  licensePlates @10 :List(LicensePlateData);
}
```

**Then rebuild:**
```bash
scons -u -j$(nproc)
```

### Phase 4: Integrate into Daemons 🔌

#### 4.1 Update stereod.py
```python
# selfdrive/stereod/stereod.py

from openpilot.selfdrive.lprd.lpr_pipeline import LPRPipeline
from openpilot.selfdrive.modeld.vision.lp_detector_hailo import LicensePlateDetectorHailo
from openpilot.selfdrive.modeld.vision.lp_recognizer_rknn import LicensePlateRecognizerRKNN

# Initialize LPR pipeline
lpr_detector = LicensePlateDetectorHailo("/path/to/tiny_yolov4_license_plates.hef")
lpr_recognizer = LicensePlateRecognizerRKNN("/path/to/lprnet.rknn")
lpr_pipeline = LPRPipeline(lpr_detector, lpr_recognizer)

def process_stereo_frame(left_frame, right_frame):
    # Existing: vehicle detection, road segmentation
    vehicles = yolo.detect(left_frame)
    road = ppliteseg.segment(left_frame)

    # NEW: License plate recognition
    plates = lpr_pipeline.process(left_frame)

    # Publish to cereal
    msg = messaging.new_message('stereoObjects')
    msg.stereoObjects.licensePlates = []
    for plate in plates:
        lp = msg.stereoObjects.licensePlates.add()
        lp.bbox = plate.bbox
        lp.text = plate.text
        lp.confidence = plate.confidence
```

#### 4.2 Update leftd.py / rightd.py
Similar integration for blindspot cameras.

### Phase 5: Testing & Validation ✅

```bash
# Test with sample images
cd /home/vcar/eop
python -c "
from selfdrive.lprd.lpr_pipeline import LPRPipeline
import cv2

# Load test image with Thai license plates
img = cv2.imread('test_thai_plate.jpg')

# Run pipeline
results = lpr_pipeline.process(img)
for plate in results:
    print(f'Detected: {plate.text} @ {plate.bbox} (conf: {plate.confidence:.2f})')
"
```

---

## Performance Considerations

### NPU Budget Impact

**Option 1: Hailo Detection + RKNN Recognition**
```
Hailo NPU:
├─ tiny_yolov4_license_plates: ~0.3 TOPS @ 30 Hz
└─ (Plenty of headroom)

RK3588 NPU:
├─ modeld (supercombo): 3.5 TOPS @ 20 Hz
├─ LPRNet (batch 10): ~0.2 TOPS @ 10 Hz
└─ Total: 3.7 TOPS / 6.0 TOPS (62% used, 2.3 TOPS free)
```

**Option 2: AXCL Detection + RKNN Recognition**
```
AX-M1 NPU (AX650N 18 TOPS INT8):
├─ stereod YOLO: 1.5 TOPS
├─ stereod PP-LiteSeg: 1.0 TOPS
├─ leftd/rightd: 5.0 TOPS
├─ License Plate Detection: ~0.5 TOPS @ 20 Hz
└─ Total: 8.0 TOPS / 18 TOPS (≈44% used)

RK3588 NPU:
├─ modeld: 3.5 TOPS
├─ LPRNet: ~0.2 TOPS
└─ Total: 3.7 TOPS / 6.0 TOPS (62% used)
```

### Latency
- **Detection**: ~10-20ms (Hailo/AXCL)
- **Recognition**: ~5-10ms per plate (RKNN batch)
- **Total pipeline**: <50ms for up to 10 plates per frame

---

## Thai License Plate Considerations

### Format
Thai license plates follow specific formats:
- **Private cars:** "กข 1234" or "1กข 2345"
- **Taxis:** Yellow plates with "กข 1234"
- **Commercial:** White on blue

### Character Set
Need to ensure LPRNet supports Thai characters:
- Numbers: 0-9
- Thai consonants: ก ข ฃ ค ... (44 characters)
- Some models may need retraining for Thai script

### Training Data
If accuracy is poor with pre-trained models:
1. Collect Thai license plate dataset
2. Fine-tune tiny_yolov4 for detection
3. Fine-tune LPRNet for Thai character recognition

---

## File Structure

```
EnhancedPilot/
├── selfdrive/
│   ├── lprd/                           # NEW: License Plate Recognition Daemon
│   │   ├── __init__.py
│   │   ├── lpr_pipeline.py             # High-level pipeline
│   │   └── models/
│   │       ├── tiny_yolov4_license_plates.hef  # Hailo detection
│   │       ├── lprnet.rknn                      # RKNN recognition
│   │       ├── lprnet_ax650.axmodel             # AXCL recognition (optional)
│   │       └── README.md
│   ├── modeld/
│   │   └── vision/
│   │       ├── lp_detector_hailo.py    # NEW: Hailo LPD wrapper
│   │       ├── lp_detector_yolo.py     # NEW: YOLO-based LPD wrapper
│   │       ├── lp_recognizer_rknn.py   # NEW: RKNN LPR wrapper
│   │       ├── lp_recognizer_axcl.py   # NEW: AXCL LPR wrapper (optional)
│   │       └── lp_recognizer_hailo.py  # NEW: Hailo LPR wrapper (optional)
│   ├── stereod/
│   │   └── stereod.py                  # MODIFIED: Add LPR calls
│   └── sided/
│       ├── leftd.py                    # MODIFIED: Add LPR calls
│       └── rightd.py                   # MODIFIED: Add LPR calls
└── tools/
    └── lpr/                            # NEW: LPR conversion tools
        ├── download_models.sh
        ├── convert_lprnet_to_axcl.sh
        └── test_thai_plates.py
```

---

## Next Steps (Prioritized)

1. ✅ **Download Hailo LPD model** - tiny_yolov4_license_plates.hef
2. ✅ **Download RKNN LPRNet ONNX** - lprnet.onnx from RKNN Model Zoo
3. ⏳ **Convert LPRNet to RKNN** - Use rknn-toolkit2
4. ⏳ **Create detection wrapper** - lp_detector_hailo.py
5. ⏳ **Create recognition wrapper** - lp_recognizer_rknn.py
6. ⏳ **Build LPR pipeline** - lpr_pipeline.py
7. ⏳ **Update cereal schema** - Add LicensePlateData
8. ⏳ **Integrate into stereod** - Add LPR processing
9. ⏳ **Test with Thai plates** - Validate accuracy
10. ⏳ **Fine-tune if needed** - Retrain for Thai characters

---

## References

- **Hailo LPD:** `~/hailo/hailo_model_zoo/hailo_models/license_plate_detection/`
- **RKNN LPRNet:** `~/lubancat/rknn_model_zoo/examples/LPRNet/`
- **Hailo Example:** `~/hailo/Hailo-Application-Code-Examples/runtime/hailo-8/gstreamer/multistream_lpr/`
- **LPRNet Paper:** https://arxiv.org/abs/1806.10447
