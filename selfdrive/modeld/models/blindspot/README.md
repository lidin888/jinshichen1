Blind-spot models shared by leftd/rightd.

Place AX650N `.axmodel` binaries here for the PCIe accelerator.
Daemons `selfdrive.leftd` and `selfdrive.rightd` fall back to this directory when the corresponding environment variables are unset.

## Available Models

### Object Detection (YOLO)
- `yolov8n_ax650n.axmodel` - YOLOv8-Nano (3.4 MB, default, recommended)
- `yolov8s_ax650n.axmodel` - YOLOv8-Small (12 MB, optional, higher accuracy)
- `yolov5s_ax650n.axmodel` - YOLOv5-Small (7.5 MB, legacy)

### Depth Estimation
- `depth_anything_v2_vits_ax650.axmodel` - Depth Anything V2 ViT-S (27 MB)

Configure the model in `selfdrive/modeld/models/inference_registry.yaml`.
