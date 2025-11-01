# AX-M1 PCIe Accelerator Integration with ADAS Pipeline

**Date**: 2025-10-24
**Target**: USB webcam/voice processes (webcamd, voiced, driverd, leftd, rightd)
**Hardware**: Radxa AICore AX-M1 on RK3588 PCIe 2.0_2
**Goal**: Offload YOLO inference from RK3588 NPU to AX-M1 PCIe accelerator

---

## Current ADAS Pipeline Architecture

### Process Overview

| Process | Function | Camera | Model | Current NPU | Target NPU |
|---------|----------|--------|-------|-------------|------------|
| **leftd** | Left blind-spot | USB /dev/video2 | YOLOv5/v8 | RK3588 | **AX-M1** |
| **rightd** | Right blind-spot | USB /dev/video3 | YOLOv5/v8 | RK3588 | **AX-M1** |
| **webcamd** | Driver webcam | USB /dev/video4 | None (capture only) | N/A | **AX-M1** (future) |
| **driverd** | Driver monitoring | webcamd frames | RKNN (stub) | RK3588 | **AX-M1** |
| **voiced** | Voice recognition | webcamd audio | SenseVoice | CPU | Stay CPU |
| **modeld** | Main vision | IMX415 /dev/video0 | Vision+Policy | RK3588 | **Keep RK3588** |

### Current Detector Implementation

**File**: `selfdrive/modeld/vision/yolo_rknn.py`
```python
class YoloRKNNDetector:
    """YOLO detector using RK3588 NPU via RKNN runtime."""

    def __init__(self, model_path: str, model_format: str = "yolov5", ...):
        from rknnlite.api import RKNNLite
        self.rknn = RKNNLite()
        self.rknn.load_rknn(model_path)  # Loads .rknn model
        self.rknn.init_runtime(core_mask=RKNNLite.NPU_CORE_ALL)

    def infer(self, image: np.ndarray) -> List[Detection]:
        """Run inference on RK3588 NPU."""
        outputs = self.rknn.inference(inputs=[image])
        return self._postprocess(outputs)
```

**Used in**:
- `selfdrive/leftd/leftd.py` (line 71): `YoloRKNNDetector(yolo_model, ...)`
- `selfdrive/rightd/rightd.py` (similar)

---

## Proposed AX-M1 Integration Architecture

### High-Level Design

```
┌──────────────────────────────────────────────────────────────┐
│                    RK3588 SoC (Host)                          │
│                                                                │
│  ┌─────────────┐   ┌─────────────┐   ┌─────────────┐         │
│  │   leftd     │   │   rightd    │   │  webcamd    │         │
│  │  (USB cam)  │   │  (USB cam)  │   │  (USB cam)  │         │
│  └──────┬──────┘   └──────┬──────┘   └──────┬──────┘         │
│         │                  │                  │                │
│         │ BGR 640×640      │ BGR 640×640      │ BGR 1280×720   │
│         ▼                  ▼                  ▼                │
│  ┌──────────────────────────────────────────────────┐         │
│  │         RGA Hardware (Image Resize)              │         │
│  └──────────────────┬───────────────────────────────┘         │
│                     │                                          │
│                     ▼                                          │
│  ┌──────────────────────────────────────────────────┐         │
│  │      AXCL Python Wrapper (common/axcl_runner.py) │         │
│  └──────────────────┬───────────────────────────────┘         │
│                     │ PCIe 2.0 ×2                              │
└─────────────────────┼──────────────────────────────────────────┘
                      │
                      ▼
┌──────────────────────────────────────────────────────────────┐
│              Radxa AICore AX-M1 (PCIe Card)                   │
│                                                                │
│  ┌──────────────────────────────────────────────────┐         │
│  │      AXCL Runtime (AX8850 Driver)                │         │
│  └──────────────────┬───────────────────────────────┘         │
│                     │                                          │
│                     ▼                                          │
│  ┌──────────────────────────────────────────────────┐         │
│  │   AX8850 NPU (24 TOPS @ INT8)                    │         │
│  │   ┌──────────┐  ┌──────────┐  ┌──────────┐      │         │
│  │   │ YOLO-L   │  │ YOLO-R   │  │ YOLO-W   │      │         │
│  │   └──────────┘  └──────────┘  └──────────┘      │         │
│  └──────────────────┬───────────────────────────────┘         │
│                     │                                          │
│                     ▼                                          │
│  ┌──────────────────────────────────────────────────┐         │
│  │   Detection Results (boxes, scores, classes)     │         │
│  └──────────────────────────────────────────────────┘         │
│                                                                │
│  Memory: 8GB LPDDR4X                                          │
└──────────────────────────────────────────────────────────────┘
```

**Key Insight**: RK3588 still handles preprocessing (RGA), AX-M1 only does NPU inference.

---

## Implementation Phases

### Phase 1: AXCL Python Wrapper (Week 1)

Create unified accelerator abstraction layer.

#### 1.1 Create Base Detector Interface

**File**: `common/npu_detector.py`
```python
from abc import ABC, abstractmethod
from typing import List, Tuple
import numpy as np

class Detection:
    """Unified detection result."""
    def __init__(self, bbox: Tuple[float, float, float, float],
                 score: float, class_id: int, class_name: str = ""):
        self.bbox = bbox  # (x1, y1, x2, y2) normalized 0-1
        self.score = score
        self.class_id = class_id
        self.class_name = class_name

class NPUDetector(ABC):
    """Abstract base class for NPU detectors."""

    @abstractmethod
    def init_runtime(self) -> None:
        """Initialize NPU runtime."""
        pass

    @abstractmethod
    def infer(self, image: np.ndarray) -> List[Detection]:
        """Run inference on image.

        Args:
            image: BGR image, uint8, shape (H, W, 3)

        Returns:
            List of Detection objects
        """
        pass

    @abstractmethod
    def cleanup(self) -> None:
        """Cleanup resources."""
        pass
```

#### 1.2 Implement AXCL Detector

**File**: `common/axcl_detector.py`
```python
import ctypes
import numpy as np
from typing import List, Optional
from openpilot.common.npu_detector import NPUDetector, Detection

class AXCLDetector(NPUDetector):
    """YOLO detector using AXERA AX8850 NPU via AXCL runtime."""

    def __init__(self, model_path: str, device_id: int = 0,
                 model_format: str = "yolov8", input_size: Tuple[int, int] = (640, 640),
                 obj_threshold: float = 0.25, nms_threshold: float = 0.45):
        """Initialize AXCL detector.

        Args:
            model_path: Path to .axmodel file (converted via Pulsar2)
            device_id: PCIe device index (0 for first AX-M1)
            model_format: "yolov5" or "yolov8"
            input_size: Model input size (width, height)
            obj_threshold: Detection confidence threshold
            nms_threshold: NMS IoU threshold
        """
        self.model_path = model_path
        self.device_id = device_id
        self.model_format = model_format
        self.input_size = input_size
        self.obj_threshold = obj_threshold
        self.nms_threshold = nms_threshold

        # Load AXCL library
        try:
            self.lib = ctypes.CDLL("/usr/lib/libaxcl.so")
        except OSError:
            raise RuntimeError("AXCL library not found. Install AXCL driver package.")

        self.engine = None
        self.initialized = False

        # COCO class names (expand as needed)
        self.class_names = [
            'person', 'bicycle', 'car', 'motorcycle', 'airplane', 'bus', 'train', 'truck',
            'boat', 'traffic light', 'fire hydrant', 'stop sign', 'parking meter', 'bench',
            # ... (80 classes total for COCO)
        ]

    def init_runtime(self) -> None:
        """Initialize AXCL runtime and load model."""
        if self.initialized:
            return

        # Initialize device
        ret = self.lib.axcl_init(self.device_id)
        if ret != 0:
            raise RuntimeError(f"Failed to initialize AXCL device {self.device_id}")

        # Create engine
        self.engine = self.lib.axcl_engine_create(self.model_path.encode())
        if not self.engine:
            raise RuntimeError(f"Failed to load model: {self.model_path}")

        # Load model to NPU
        ret = self.lib.axcl_engine_load_model(self.engine)
        if ret != 0:
            raise RuntimeError("Failed to load model to AX8850 NPU")

        self.initialized = True
        print(f"✅ AXCL detector initialized: {self.model_path} on device {self.device_id}")

    def infer(self, image: np.ndarray) -> List[Detection]:
        """Run YOLO inference on AX8850 NPU.

        Args:
            image: BGR image, uint8, shape (H, W, 3)
                   Should be preprocessed to model input size (640×640)

        Returns:
            List of Detection objects
        """
        if not self.initialized:
            raise RuntimeError("AXCL detector not initialized. Call init_runtime() first.")

        # Ensure correct input format
        assert image.dtype == np.uint8, "Image must be uint8"
        assert image.shape[:2] == self.input_size[::-1], f"Expected {self.input_size[::-1]}, got {image.shape[:2]}"

        # Prepare input buffer
        input_ptr = image.ctypes.data_as(ctypes.c_void_p)
        input_size = image.nbytes

        # Set input
        ret = self.lib.axcl_engine_set_input(
            self.engine, 0, input_ptr, input_size
        )
        if ret != 0:
            raise RuntimeError("Failed to set input")

        # Run inference
        ret = self.lib.axcl_engine_run(self.engine)
        if ret != 0:
            raise RuntimeError("Inference failed")

        # Get output
        output_ptr = ctypes.c_void_p()
        output_size = ctypes.c_size_t()
        ret = self.lib.axcl_engine_get_output(
            self.engine, 0, ctypes.byref(output_ptr), ctypes.byref(output_size)
        )
        if ret != 0:
            raise RuntimeError("Failed to get output")

        # Convert output to numpy
        output = np.ctypeslib.as_array(
            ctypes.cast(output_ptr, ctypes.POINTER(ctypes.c_float)),
            shape=(output_size.value // 4,)  # float32
        )

        # Post-process based on model format
        if self.model_format == "yolov8":
            detections = self._postprocess_yolov8(output)
        else:
            detections = self._postprocess_yolov5(output)

        return detections

    def _postprocess_yolov8(self, output: np.ndarray) -> List[Detection]:
        """Post-process YOLOv8 output.

        YOLOv8 output shape: (1, 84, 8400)
        - 84 = 4 (bbox) + 80 (class scores)
        - 8400 = 80×80 + 40×40 + 20×20 feature maps
        """
        # Reshape output
        output = output.reshape(1, 84, 8400)  # (batch, channels, anchors)
        output = output.transpose(0, 2, 1)    # (batch, anchors, channels)

        detections = []
        for i in range(output.shape[1]):  # For each anchor
            box = output[0, i, :4]        # bbox (cx, cy, w, h)
            scores = output[0, i, 4:]     # class scores

            max_score = scores.max()
            if max_score < self.obj_threshold:
                continue

            class_id = scores.argmax()

            # Convert from (cx, cy, w, h) to (x1, y1, x2, y2)
            x1 = (box[0] - box[2] / 2) / self.input_size[0]
            y1 = (box[1] - box[3] / 2) / self.input_size[1]
            x2 = (box[0] + box[2] / 2) / self.input_size[0]
            y2 = (box[1] + box[3] / 2) / self.input_size[1]

            detections.append(Detection(
                bbox=(x1, y1, x2, y2),
                score=max_score,
                class_id=class_id,
                class_name=self.class_names[class_id] if class_id < len(self.class_names) else str(class_id)
            ))

        # Apply NMS
        detections = self._nms(detections, self.nms_threshold)

        return detections

    def _nms(self, detections: List[Detection], iou_threshold: float) -> List[Detection]:
        """Non-maximum suppression."""
        if not detections:
            return []

        # Sort by score descending
        detections = sorted(detections, key=lambda d: d.score, reverse=True)

        keep = []
        while detections:
            best = detections.pop(0)
            keep.append(best)

            # Remove overlapping boxes
            detections = [
                d for d in detections
                if self._iou(best.bbox, d.bbox) < iou_threshold
            ]

        return keep

    def _iou(self, box1: Tuple[float, float, float, float],
             box2: Tuple[float, float, float, float]) -> float:
        """Compute IoU between two boxes."""
        x1 = max(box1[0], box2[0])
        y1 = max(box1[1], box2[1])
        x2 = min(box1[2], box2[2])
        y2 = min(box1[3], box2[3])

        inter_area = max(0, x2 - x1) * max(0, y2 - y1)
        box1_area = (box1[2] - box1[0]) * (box1[3] - box1[1])
        box2_area = (box2[2] - box2[0]) * (box2[3] - box2[1])

        union_area = box1_area + box2_area - inter_area
        return inter_area / union_area if union_area > 0 else 0

    def cleanup(self) -> None:
        """Cleanup AXCL resources."""
        if self.engine:
            self.lib.axcl_engine_destroy(self.engine)
            self.engine = None

        if self.initialized:
            self.lib.axcl_finalize(self.device_id)
            self.initialized = False

    def __del__(self):
        """Destructor."""
        self.cleanup()
```

#### 1.3 Update RKNN Detector to Use Interface

**File**: `selfdrive/modeld/vision/yolo_rknn.py` (refactor)
```python
from openpilot.common.npu_detector import NPUDetector, Detection

class YoloRKNNDetector(NPUDetector):
    """YOLO detector using RK3588 NPU via RKNN runtime."""

    # ... (existing code, but inherit from NPUDetector)

    def init_runtime(self) -> None:
        """Initialize RKNN runtime."""
        self.rknn.init_runtime(core_mask=RKNNLite.NPU_CORE_ALL)

    def infer(self, image: np.ndarray) -> List[Detection]:
        """Run inference on RK3588 NPU."""
        # ... (existing inference code)

    def cleanup(self) -> None:
        """Cleanup RKNN resources."""
        if self.rknn:
            self.rknn.release()
```

---

### Phase 2: Detector Factory (Week 2)

Create automatic detector selection based on hardware availability.

#### 2.1 Detector Factory

**File**: `common/detector_factory.py`
```python
import os
from typing import Optional
from openpilot.common.npu_detector import NPUDetector

def create_detector(
    model_path: str,
    model_format: str = "yolov5",
    input_size: Tuple[int, int] = (640, 640),
    obj_threshold: float = 0.25,
    nms_threshold: float = 0.45,
    prefer_pcie: bool = True
) -> Optional[NPUDetector]:
    """Factory function to create appropriate detector based on hardware.

    Priority:
    1. AX-M1 PCIe accelerator (if available and prefer_pcie=True)
    2. RK3588 NPU (fallback)

    Args:
        model_path: Path to model (.axmodel for AX-M1, .rknn for RK3588)
        model_format: "yolov5" or "yolov8"
        input_size: Model input size
        obj_threshold: Detection confidence threshold
        nms_threshold: NMS IoU threshold
        prefer_pcie: Prefer PCIe accelerator over built-in NPU

    Returns:
        NPUDetector instance or None if no hardware available
    """
    # Check for AX-M1 PCIe accelerator
    if prefer_pcie and os.path.exists("/dev/axera0"):
        try:
            from openpilot.common.axcl_detector import AXCLDetector

            # Convert .rknn path to .axmodel path if needed
            if model_path.endswith('.rknn'):
                axmodel_path = model_path.replace('.rknn', '.axmodel')
                if not os.path.exists(axmodel_path):
                    print(f"⚠️ AX-M1 model not found: {axmodel_path}")
                    print(f"   Falling back to RK3588 NPU")
                else:
                    model_path = axmodel_path

            if model_path.endswith('.axmodel') and os.path.exists(model_path):
                detector = AXCLDetector(
                    model_path=model_path,
                    device_id=0,
                    model_format=model_format,
                    input_size=input_size,
                    obj_threshold=obj_threshold,
                    nms_threshold=nms_threshold
                )
                print(f"✅ Using AX-M1 PCIe accelerator: {model_path}")
                return detector
        except Exception as e:
            print(f"⚠️ Failed to initialize AX-M1: {e}")
            print(f"   Falling back to RK3588 NPU")

    # Fallback to RK3588 NPU
    try:
        from openpilot.selfdrive.modeld.vision.yolo_rknn import YoloRKNNDetector

        if not model_path.endswith('.rknn'):
            print(f"⚠️ RK3588 requires .rknn model, got: {model_path}")
            return None

        if not os.path.exists(model_path):
            print(f"⚠️ Model not found: {model_path}")
            return None

        detector = YoloRKNNDetector(
            model_path=model_path,
            model_format=model_format,
            input_size=input_size,
            obj_threshold=obj_threshold,
            nms_threshold=nms_threshold
        )
        print(f"✅ Using RK3588 NPU: {model_path}")
        return detector
    except Exception as e:
        print(f"❌ Failed to initialize RK3588 NPU: {e}")
        return None
```

---

### Phase 3: Update leftd/rightd/driverd (Week 3)

Modify processes to use detector factory.

#### 3.1 Update leftd.py

**File**: `selfdrive/leftd/leftd.py` (lines 63-80)

**Before**:
```python
from selfdrive.modeld.vision.yolo_rknn import YoloRKNNDetector

self.detector: YoloRKNNDetector | None = None
yolo_model = os.getenv("LEFT_YOLO_MODEL") or os.getenv("SIDE_YOLO_MODEL")
if yolo_model:
    try:
        self.detector = YoloRKNNDetector(
            yolo_model,
            model_format=os.getenv("LEFT_YOLO_FORMAT", "yolov5"),
            input_size=(int(width_str), int(height_str)),
            obj_threshold=float(os.getenv("LEFT_YOLO_CONF", "0.25")),
            nms_threshold=float(os.getenv("LEFT_YOLO_NMS", "0.45")),
        )
    except Exception as e:
        print(f"⚠️ Left YOLO detector unavailable: {e}")
```

**After**:
```python
from openpilot.common.detector_factory import create_detector
from openpilot.common.npu_detector import NPUDetector

self.detector: NPUDetector | None = None
yolo_model = os.getenv("LEFT_YOLO_MODEL") or os.getenv("SIDE_YOLO_MODEL")
if yolo_model:
    input_shape = os.getenv("LEFT_YOLO_INPUT", "640x640").lower().replace(" ", "")
    width_str, height_str = input_shape.split("x")

    self.detector = create_detector(
        model_path=yolo_model,
        model_format=os.getenv("LEFT_YOLO_FORMAT", "yolov5"),
        input_size=(int(width_str), int(height_str)),
        obj_threshold=float(os.getenv("LEFT_YOLO_CONF", "0.25")),
        nms_threshold=float(os.getenv("LEFT_YOLO_NMS", "0.45")),
        prefer_pcie=True  # Prefer AX-M1 over RK3588
    )

    if self.detector:
        self.detector.init_runtime()
```

**Changes**:
- Import `create_detector` factory instead of `YoloRKNNDetector`
- Use `NPUDetector` interface type
- Factory automatically selects AX-M1 or RK3588
- Explicitly call `init_runtime()`

#### 3.2 Update rightd.py

Same changes as leftd.py.

#### 3.3 Update driverd.py

**File**: `selfdrive/driverd/driverd.py` (add YOLO detection)

Currently driverd has placeholder for driver monitoring. Add actual YOLO detection:

```python
from openpilot.common.detector_factory import create_detector
from openpilot.common.npu_detector import NPUDetector

class DriverMonitoring:
    def __init__(self):
        # ... existing code ...

        # Add YOLO detector for driver monitoring
        dm_model = os.getenv("DRIVER_YOLO_MODEL") or "/data/models/yolov8n_driver.axmodel"
        self.detector: NPUDetector | None = None

        if os.path.exists(dm_model):
            self.detector = create_detector(
                model_path=dm_model,
                model_format="yolov8",
                input_size=(640, 640),
                obj_threshold=0.5,  # Higher threshold for driver
                nms_threshold=0.45,
                prefer_pcie=True  # Use AX-M1
            )

            if self.detector:
                self.detector.init_runtime()

    def process_frame(self, frame: np.ndarray):
        if self.detector:
            # Resize frame for YOLO
            yolo_input = self.rga_pool.resize_for_yolo(frame)

            # Detect (face, phone, distraction)
            detections = self.detector.infer(yolo_input)

            # Process detections
            # ... (check for face, phone, eyes closed, etc.)
```

---

### Phase 4: Environment Configuration (Week 3)

Update environment variables for AX-M1 usage.

#### 4.1 Model Paths

**File**: `/data/openpilot_env.sh` (create if not exists)
```bash
# USB camera YOLO models
export SIDE_YOLO_MODEL="/data/models/yolov8s_blindspot.axmodel"  # For leftd/rightd on AX-M1
export SIDE_YOLO_FORMAT="yolov8"
export SIDE_YOLO_INPUT="640x640"
export SIDE_YOLO_CONF="0.25"
export SIDE_YOLO_NMS="0.45"

# Driver monitoring YOLO model
export DRIVER_YOLO_MODEL="/data/models/yolov8n_driver.axmodel"  # On AX-M1

# Fallback models for RK3588 NPU (if AX-M1 not available)
export SIDE_YOLO_MODEL_RKNN="/data/models/yolov8s_blindspot.rknn"
export DRIVER_YOLO_MODEL_RKNN="/data/models/yolov8n_driver.rknn"

# Main vision model (stays on RK3588 NPU)
export MODEL_PATH="/data/models/supercombo.rknn"
```

#### 4.2 Launch Script Update

**File**: `launch_openpilot.sh` (add AX-M1 check)
```bash
#!/bin/bash

# Source environment
source /data/openpilot_env.sh

# Check for AX-M1 PCIe accelerator
if [ -e /dev/axera0 ]; then
    echo "✅ AX-M1 PCIe accelerator detected"

    # Verify AXCL driver loaded
    if lsmod | grep -q axcl; then
        echo "✅ AXCL driver loaded"
    else
        echo "⚠️ AXCL driver not loaded, loading..."
        sudo modprobe axcl
    fi

    # Check AXCL library
    if [ -f /usr/lib/libaxcl.so ]; then
        echo "✅ AXCL runtime library found"
    else
        echo "❌ AXCL runtime library not found"
        echo "   Install: sudo dpkg -i axcl-driver-*.deb"
    fi

    # Verify models
    if [ -f "$SIDE_YOLO_MODEL" ]; then
        echo "✅ AX-M1 blind-spot model found: $SIDE_YOLO_MODEL"
    else
        echo "⚠️ AX-M1 blind-spot model not found, will use RK3588 fallback"
    fi
else
    echo "ℹ️ AX-M1 not detected, using RK3588 NPU only"
fi

# Launch openpilot
cd /data/openpilot
exec ./manager.py
```

---

## Testing and Validation

### Phase 5: Validation (Week 4)

#### 5.1 Hardware Verification

```bash
# Check PCIe device
lspci | grep -i axera
# Expected: 0000:01:00.0 Processing accelerators: AXERA AX8850

# Check driver
axcl-smi info
# Expected: Shows device temperature, NPU utilization, memory

# Test model
axcl_run_model -m /data/models/yolov8s_blindspot.axmodel -w 3 -r 100
# Expected: ~4.5ms per inference
```

#### 5.2 Integration Testing

```bash
# Test leftd with AX-M1
LEFT_YOLO_MODEL=/data/models/yolov8s_blindspot.axmodel python selfdrive/leftd/leftd.py

# Expected logs:
# ✅ Using AX-M1 PCIe accelerator: /data/models/yolov8s_blindspot.axmodel
# ✅ AXCL detector initialized: /data/models/yolov8s_blindspot.axmodel on device 0
# Frame 0: 3 detections (car, truck, person)
```

#### 5.3 Performance Benchmarking

```python
# Test script: tools/test_ax_m1_performance.py
import time
import numpy as np
from openpilot.common.detector_factory import create_detector

detector = create_detector(
    "/data/models/yolov8s_blindspot.axmodel",
    model_format="yolov8",
    input_size=(640, 640)
)
detector.init_runtime()

# Warm-up
dummy_image = np.zeros((640, 640, 3), dtype=np.uint8)
for _ in range(10):
    detector.infer(dummy_image)

# Benchmark
latencies = []
for _ in range(100):
    start = time.monotonic()
    detections = detector.infer(dummy_image)
    latency = (time.monotonic() - start) * 1000  # ms
    latencies.append(latency)

print(f"Mean latency: {np.mean(latencies):.2f} ms")
print(f"P99 latency: {np.percentile(latencies, 99):.2f} ms")
# Expected: Mean ~4.5ms, P99 ~6ms
```

---

## Deployment Checklist

- [ ] **Hardware**: AX-M1 installed in PCIe 2.0_2 slot
- [ ] **Driver**: AXCL driver package installed (`sudo dpkg -i axcl-driver-*.deb`)
- [ ] **Models**: Convert YOLO models via Pulsar2 (`.onnx` → `.axmodel`)
- [ ] **Code**: Implement `axcl_detector.py` and `detector_factory.py`
- [ ] **Integration**: Update leftd/rightd/driverd to use factory
- [ ] **Configuration**: Set environment variables for model paths
- [ ] **Testing**: Verify inference latency < 5ms
- [ ] **Validation**: Run full ADAS pipeline with AX-M1

---

## Rollback Strategy

If AX-M1 integration fails, system automatically falls back to RK3588 NPU:

1. **Automatic Fallback**: `detector_factory.py` tries AX-M1, falls back to RK3588
2. **Manual Fallback**: Set `prefer_pcie=False` in environment
3. **Complete Rollback**: Remove AX-M1 models, system uses `.rknn` models on RK3588

**No code changes needed** - factory pattern handles graceful degradation.

---

## Expected Performance Improvement

| Metric | Before (RK3588) | After (AX-M1) | Improvement |
|--------|-----------------|---------------|-------------|
| **leftd latency** | ~18ms | ~4.5ms | **4× faster** |
| **rightd latency** | ~18ms | ~4.5ms | **4× faster** |
| **driverd latency** | Software (slow) | ~4.5ms | **Hardware accelerated** |
| **RK3588 NPU load** | 100% (saturated) | 80% (freed) | **20% capacity freed** |
| **modeld latency** | 25ms | 20ms → **25% faster** | Freed NPU capacity |

---

**Status**: 📋 Ready for Implementation (4-week timeline)
**Prerequisites**: AX-M1 hardware, AXCL driver, Pulsar2 toolchain
**Next Step**: Phase 1 - Implement AXCL Python wrapper
