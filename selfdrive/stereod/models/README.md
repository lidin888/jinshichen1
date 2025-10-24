# Stereod RKNN Models

This directory contains RKNN models for stereod inference on RK3588 NPU.

## Available Models

### YOLOv8n-seg (Recommended)
- **File:** `yolov8n_seg_rk3588.rknn`
- **Size:** 5.9 MB
- **Purpose:** Instance segmentation (bounding boxes + pixel masks)
- **Input:** 640×640 RGB
- **NPU Cost:** ~1.5 TOPS @ 15 Hz
- **Source:** Lubancat garbage detection example (TACO dataset)
- **Classes:** See `taco_labels.txt` (61 garbage classes)
- **Note:** Needs retraining for vehicles + potholes

### YOLOv5s-seg (Backup)
- **File:** `yolov5s_seg.rknn`
- **Size:** 11 MB
- **Purpose:** Instance segmentation (anchor-based)
- **Input:** 640×640 RGB
- **NPU Cost:** ~1.8 TOPS @ 15 Hz
- **Note:** Larger and slower than YOLOv8n-seg

## Label Files

### taco_labels.txt
Original TACO garbage detection classes. Example classes:
- 61 classes total (aluminum foil, battery, plastic bottles, etc.)
- Not suitable for vehicle/pothole detection
- **Action needed:** Retrain model or create custom label mapping

## Model Retraining (TODO)

### Required Classes
For vehicle/pothole detection, retrain YOLOv8n-seg with these classes:
1. **Vehicles:**
   - car
   - truck
   - bus
   - motorcycle
   - bicycle
   - person

2. **Hazards:**
   - pothole
   - bump
   - crack
   - road_damage

### Training Steps
1. Collect dataset with stereo camera
2. Label with segmentation masks (use labelme/CVAT)
3. Export to YOLO format
4. Train YOLOv8n-seg:
   ```bash
   yolo segment train model=yolov8n-seg.pt data=custom.yaml epochs=100
   ```
5. Export to ONNX:
   ```bash
   yolo export model=best.pt format=onnx opset=13
   ```
6. Convert ONNX → RKNN on x86_64 PC:
   ```bash
   python3 ~/lubancat/.../onnx2rknn.py \
     --model yolov8n_custom.onnx \
     --platform rk3588 \
     --dtype i8 \
     --output yolov8n_custom_rk3588.rknn
   ```

## Usage in stereod

Set environment variable:
```bash
export STEREO_YOLO_MODEL="$(pwd)/selfdrive/stereod/models/yolov8n_seg_rk3588.rknn"
export STEREO_YOLO_FORMAT="yolov8"
```

Or use absolute path in launch script.

## Model Performance

| Model | Size | TOPS | FPS | Accuracy |
|-------|------|------|-----|----------|
| YOLOv8n-seg | 5.9 MB | 1.5 | 15 Hz | mAP 0.80 (TACO) |
| YOLOv5s-seg | 11 MB | 1.8 | 12 Hz | mAP 0.82 (COCO) |

## PP-LiteSeg (Future)

When PP-LiteSeg RKNN model is available, add here:
- **File:** `pp_liteseg_rk3588.rknn` (not yet converted)
- **Purpose:** Semantic road/lane segmentation
- **Input:** 512×512 RGB
- **NPU Cost:** ~1.0 TOPS @ 15 Hz
- **Conversion:** Requires x86_64 PC + rknn-toolkit2

## References

- Source: `~/lubancat/lubancat_ai_manual_code/example/`
- RKNN docs: https://github.com/rockchip-linux/rknn-toolkit2
- YOLOv8 docs: https://docs.ultralytics.com/
