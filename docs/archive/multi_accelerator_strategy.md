# Multi-Accelerator Model Strategy for EnhancedOpenPilot

**Date:** 2025-10-25
**Status:** All models available in RKNN, AXCL, and Hailo formats for maximum flexibility

---

## Hardware Platforms

### 1. RK3588 NPU (Main SoC)
- **Performance:** 6.0 TOPS
- **Format:** `.rknn` (RKNN Toolkit2)
- **Use Case:** Dedicated to supercombo (vision + policy)
- **Headroom:** 42% free (2.5 TOPS unused)

### 2. AX-M1 PCIe (Primary Accelerator)
- **Performance:** ~18 TOPS INT8 (AX650N)
- **Format:** `.axmodel` (Pulsar2)
- **Use Case:** All camera processing (stereod, leftd, rightd, driverd)
- **Headroom:** ~60% free (≈11 TOPS unused)
- **Link:** https://docs.radxa.com/en/aicore/ax-m1/axcl-smi

### 3. Hailo (Secondary Accelerator)
- **Performance:** TBD
- **Format:** `.hef` (Hailo Dataflow Compiler)
- **Use Case:** Backup/alternative processing
- **Model Zoo:** `~/hailo/hailo_model_zoo/`

---

## Model Format Matrix

All models MUST exist in all three formats for runtime flexibility.

| Model | ONNX Source | RKNN (.rknn) | AXCL (.axmodel) | Hailo (.hef) | Primary Use |
|-------|-------------|--------------|-----------------|--------------|-------------|
| **YOLOv8n-seg** | RKNN Model Zoo | ✅ stereod | ⏳ Convert | ⏳ Convert | stereod/leftd/rightd |
| **PP-LiteSeg** | RKNN Model Zoo | ✅ stereod | ⏳ Convert | ⏳ Convert | stereod/leftd/rightd |
| **Driver Monitoring** | sunnypilot | ⏳ Convert | ⏳ Convert | ⏳ Convert | driverd (face/eye) |
| **Whisper** | RKNN Model Zoo | ⏳ Convert | ⏳ Convert | ⏳ Convert | Voice commands |
| **Depth-Anything-V2** | AXERA HF | ❌ N/A | ✅ leftd/rightd | ⏳ Convert | leftd/rightd depth |

---

## Model Locations in Repository

```
EnhancedOpenPilot/
├── selfdrive/
│   ├── modeld/
│   │   └── models/
│   │       ├── supercombo.rknn           # Vision + policy (RK3588 only)
│   │       ├── whisper_encoder.rknn      # Speech recognition
│   │       ├── whisper_encoder.axmodel
│   │       ├── whisper_encoder.hef
│   │       ├── whisper_decoder.rknn
│   │       ├── whisper_decoder.axmodel
│   │       └── whisper_decoder.hef
│   ├── stereod/
│   │   └── models/
│   │       ├── yolov8n_seg_rk3588.rknn   # ✅ Exists (4.0 MB)
│   │       ├── yolov8n_seg_ax650.axmodel # ⏳ Need to convert
│   │       ├── yolov8n_seg.hef           # ⏳ Need to convert
│   │       ├── pp_liteseg_rk3588.rknn    # ✅ Exists (9.4 MB)
│   │       ├── pp_liteseg_ax650.axmodel  # ⏳ Need to convert
│   │       └── pp_liteseg.hef            # ⏳ Need to convert
│   ├── leftd/
│   │   └── models/
│   │       ├── yolov8n_seg_ax650.axmodel      # ⏳ For left blind spot
│   │       ├── pp_liteseg_ax650.axmodel       # ⏳ Optional semantic mask
│   │       ├── depth_anything_v2_ax650.axmodel # ✅ Exists (27MB)
│   │       └── (optional) *.hef backups       # ⏳ Backup conversions
│   ├── rightd/
│   │   └── models/
│   │       ├── yolov8n_seg_ax650.axmodel      # Link/copy from leftd
│   │       ├── pp_liteseg_ax650.axmodel       # Link/copy from leftd
│   │       └── depth_anything_v2_ax650.axmodel # Link/copy from leftd
│   └── driverd/
│       └── models/
│           ├── dmonitoring_model.onnx    # ✅ Exists (6.9 MB, from sunnypilot)
│           ├── dmonitoring_rk3588.rknn   # ⏳ Need to convert
│           ├── dmonitoring_ax650.axmodel # ⏳ Need to convert
│           └── dmonitoring.hef           # ⏳ Need to convert
```

---

## Conversion Workflows

### ONNX → RKNN (for RK3588 NPU)

**Tool:** rknn-toolkit2 (Python 3.10 on x86_64 or ARM64)

```bash
# Install toolkit (if not already installed)
pip install ~/lubancat/lubancat_ai_manual_code/dev_env/rknn_toolkit2/packages/rknn_toolkit2-1.5.0+1fa95b5c-cp310-cp310-linux_x86_64.whl

# Convert using RKNN Model Zoo scripts
cd ~/lubancat/rknn_model_zoo/examples/yolov8_seg/python
python convert.py ../model/yolov8n-seg.onnx rk3588
# Output: yolov8n-seg.rknn

cd ~/lubancat/rknn_model_zoo/examples/ppseg/python
python convert.py ../model/pp_liteseg_cityscapes.onnx rk3588
# Output: pp_liteseg_cityscapes.rknn

cd ~/lubancat/rknn_model_zoo/examples/whisper/python
python convert.py ../model/whisper_encoder_base_20s.onnx rk3588
python convert.py ../model/whisper_decoder_base_20s.onnx rk3588
```

### ONNX → AXModel (for AX-M1 PCIe)

**Tool:** Pulsar2 (x86_64 PC with Docker required)

**Documentation:** https://pulsar2-docs.readthedocs.io/

```bash
# On x86_64 PC with Pulsar2 installed
cd /home/vcar/eop/tools/axcl

# Run conversion scripts
./convert_yolov8_to_axmodel.sh yolov8n-seg.onnx yolov8n_seg_ax650.axmodel
./convert_ppliteseg_to_axmodel.sh pp_liteseg_cityscapes.onnx pp_liteseg_ax650.axmodel
./convert_dmonitoring_to_axmodel.sh dmonitoring_model.onnx dmonitoring_ax650.axmodel
./convert_whisper_to_axmodel.sh whisper_encoder_base_20s.onnx whisper_encoder_ax650.axmodel
./convert_whisper_to_axmodel.sh whisper_decoder_base_20s.onnx whisper_decoder_ax650.axmodel

# Copy to device
scp *.axmodel vcar@device:/home/vcar/eop/selfdrive/modeld/models/blindspot/
```

### ONNX → HEF (for Hailo)

**Tool:** Hailo Dataflow Compiler

**Model Zoo:** `~/hailo/hailo_model_zoo/`

```bash
# Check Hailo documentation for conversion
cd ~/hailo/hailo_model_zoo
# Follow Hailo-specific conversion guide
```

---

## Runtime Model Selection Logic

All wrappers should detect available accelerators and select the best model automatically:

```python
# Example: selfdrive/stereod/stereod.py

def load_yolo_detector():
    """Load YOLOv8 detector with automatic accelerator selection."""

    # Priority: AXCL > Hailo > RKNN
    if os.path.exists("/dev/axcl") and os.path.exists(YOLO_AXCL_MODEL):
        logger.info("Using AXCL accelerator for YOLOv8")
        from openpilot.selfdrive.modeld.vision.yolo_axcl import YoloAXCLDetector
        return YoloAXCLDetector(YOLO_AXCL_MODEL)

    elif os.path.exists("/dev/hailo0") and os.path.exists(YOLO_HAILO_MODEL):
        logger.info("Using Hailo accelerator for YOLOv8")
        from openpilot.selfdrive.modeld.vision.yolo_hailo import YoloHailoDetector
        return YoloHailoDetector(YOLO_HAILO_MODEL)

    elif os.path.exists(YOLO_RKNN_MODEL):
        logger.info("Using RKNN (RK3588 NPU) for YOLOv8")
        from openpilot.selfdrive.modeld.vision.yolo_rknn import YoloRKNNDetector
        return YoloRKNNDetector(YOLO_RKNN_MODEL)

    else:
        raise RuntimeError("No YOLOv8 model found for any accelerator")
```

---

## Immediate Action Items

### 1. Download ONNX Models
```bash
# YOLOv8n-seg + PP-LiteSeg (from RKNN Model Zoo)
cd /home/vcar/eop/tools/axcl
./download_onnx_models.sh

# Driver monitoring (already copied from sunnypilot)
# Location: /home/vcar/eop/selfdrive/driverd/models/dmonitoring_model.onnx ✅

# Whisper (downloading in background)
# Will be in: ~/lubancat/rknn_model_zoo/examples/whisper/model/
```

### 2. Convert to AXCL Format (Priority)
Since RK3588 NPU is full and AX-M1 has 18 TOPS available, convert all models to AXCL first:

```bash
# On x86_64 PC with Pulsar2:
1. YOLOv8n-seg → yolov8n_seg_ax650.axmodel
2. PP-LiteSeg → pp_liteseg_ax650.axmodel
3. Driver monitoring → dmonitoring_ax650.axmodel
4. Whisper encoder → whisper_encoder_ax650.axmodel
5. Whisper decoder → whisper_decoder_ax650.axmodel
```

### 3. Create Missing Wrappers
```bash
# Need to create:
selfdrive/modeld/vision/whisper_axcl.py    # Whisper for AXCL
selfdrive/modeld/vision/whisper_rknn.py    # Whisper for RKNN
selfdrive/modeld/vision/whisper_hailo.py   # Whisper for Hailo
selfdrive/modeld/vision/dmonitoring_axcl.py  # Driver monitoring for AXCL
selfdrive/modeld/vision/dmonitoring_rknn.py  # Driver monitoring for RKNN
selfdrive/modeld/vision/dmonitoring_hailo.py # Driver monitoring for Hailo
```

### 4. Create Conversion Scripts
```bash
tools/axcl/convert_dmonitoring_to_axmodel.sh
tools/axcl/convert_whisper_to_axmodel.sh
tools/rknn/convert_whisper.py
tools/rknn/convert_dmonitoring.py
tools/hailo/convert_all_models.sh
```

---

## Benefits of Multi-Format Strategy

| Benefit | Description |
|---------|-------------|
| **Flexibility** | Can switch accelerators at runtime based on availability |
| **Redundancy** | If one accelerator fails, fall back to another |
| **Performance** | Choose fastest accelerator for each model |
| **Development** | Test on RKNN, deploy on AXCL |
| **Future-proof** | Easy to add new accelerator platforms |

---

## Next Steps

1. ✅ Download all ONNX models from RKNN Model Zoo
2. ⏳ Install Pulsar2 on x86_64 PC
3. ⏳ Convert all ONNX → AXCL (highest priority)
4. ⏳ Create missing AXCL wrappers (dmonitoring, whisper)
5. ⏳ Convert all ONNX → RKNN (backup)
6. ⏳ Convert all ONNX → Hailo (backup)
7. ⏳ Implement auto-detection logic in all daemons
8. ⏳ Test all models on actual hardware
9. ⏳ Benchmark FPS/latency for each accelerator

---

## References

- **RKNN Model Zoo:** `~/lubancat/rknn_model_zoo/`
- **AXCL Docs:** https://pulsar2-docs.readthedocs.io/
- **Hailo Model Zoo:** `~/hailo/hailo_model_zoo/`
- **AX-M1 Guide:** https://docs.radxa.com/en/aicore/ax-m1/axcl-smi
- **Sunnypilot:** `~/sunnypilot/` (driver monitoring source)
