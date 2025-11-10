# Model Conversion Status for leftd/rightd Integration

## Summary
Investigation into converting PP-LiteSeg and HITNet models to AXCL .axmodel format for use on the PCIe AX650N NPU (leftd/rightd).

## Available Models

### PP-LiteSeg (Road Segmentation)
**RKNN Format (RK3588 Main NPU):**
- ✅ `/home/vcar/lubancat/models_rk3588/pp_liteseg_rk3588.rknn` (9.4 MB)
- ✅ `/home/vcar/EnhancedOpenpilot/selfdrive/modeld/models/blindspot/pp_liteseg_rk3588.rknn` (9.4 MB, copied)
- Currently used by stereod on main RK3588 NPU

**ONNX Format:**
- ⚠️ `/home/vcar/AXCL/models/onnx/pp_liteseg_512x512.onnx` (88 MB)
  - Downloaded from PaddleSeg, but appears to be PaddlePaddle format (.pdparams), not true ONNX
  - Needs proper ONNX export from PaddleSeg framework

**AXCL Format (AX650N PCIe NPU):**
- ❌ Not available
- Conversion blocked: Pulsar2 requires calibration dataset (50-100 road images with semantic labels)

### HITNet (Stereo Depth)
**ONNX Format:**
- ✅ `/home/vcar/AXCL/models/PINTO_model_zoo/142_HITNET/flyingthings_finalpass_xl/saved_model_480x640/model_float32.onnx` (8.6 MB)
- ✅ Copied to `/home/vcar/AXCL/models/onnx/hitnet_flyingthings_480x640.onnx`
- Input: (1, 6, 480, 640) - concatenated left+right stereo pair
- Output: disparity maps (480x640)
- 137 Conv ops, 133 LeakyReLU

**AXCL Format (AX650N PCIe NPU):**
- ❌ Not available
- Conversion blocked: Pulsar2 requires calibration dataset (stereo image pairs with ground truth disparity)

**Alternative Models Available:**
- eth3d variant: 3.4 MB ONNX
- middlebury_d400 variant: 7.5 MB ONNX (Intel RealSense D400 trained)

## Conversion Blockers

### Issue: Calibration Data Required
Pulsar2 Docker toolchain (AXCL model compiler) requires calibration datasets for INT8 quantization:
- **PP-LiteSeg**: 50-100 road images (Cityscapes format recommended)
- **HITNet**: 20-50 stereo image pairs with ground truth disparity maps

### Error Log
```
yamain.common.error.CodeException: (<ErrorCode.QuantError: 3>, Exception('unsupport archive format, file: '))
```

Pulsar2 expected a .tar/.zip calibration dataset but none was provided.

## Options Forward

### Option 1: Use RKNN Models on AX650N (Cross-Platform)
**Feasibility:** Unknown
- Check if AX650N NPU can run RKNN models (unlikely - different architecture)
- RKNN is Rockchip-specific format

### Option 2: Prepare Calibration Datasets
**PP-LiteSeg Calibration:**
```bash
# Collect 50-100 road images from dashcam
# Format: RGB images 512x512 or 1024x512
# Store in: ~/AXCL/calibration_data/pp_liteseg/
```

**HITNet Calibration:**
```bash
# Collect 20-50 stereo image pairs
# Format: left_NNNN.png, right_NNNN.png (480x640)
# Store in: ~/AXCL/calibration_data/hitnet/
```

Then update Pulsar2 config:
```json
{
  "model_type": "ONNX",
  "quant": {
    "input_configs": [{
      "tensor_name": "input",
      "calibration_dataset": "/models/calibration/images.tar"
    }],
    "calibration_method": "MinMax"
  }
}
```

### Option 3: Use Alternative Models
**For Road Segmentation:**
- BiSeNetV2 (available in PINTO zoo #057)
- ENet (available in PINTO zoo #069)
- DeepLabV3 (available in PINTO zoo #001)

**For Stereo Depth:**
- Continue using OpenCV SGBM (CPU-based, currently in stereod)
- CREStereo (PINTO zoo has ONNX versions)
- Fast-ACVNet (more accurate but heavier)

### Option 4: Skip Conversion, Use Main NPU
**Current Architecture:**
- stereod: PP-LiteSeg + YOLOv8n (RK3588 NPU, 6.0 TOPS used)
- leftd/rightd: YOLOv8n + DepthAnything (AX650N PCIe, 4.6 TOPS used)

**Proposal:**
- Keep PP-LiteSeg on main NPU (stereod only)
- leftd/rightd: Focus on object detection (YOLO) + monocular depth (DepthAnything)
- Use geometric projections to infer lateral drivable area from forward-facing segmentation

This avoids needing lateral segmentation models entirely while still supporting safe lane changes.

## Recommendations

**Short Term (Current Sprint):**
1. Use existing RKNN PP-LiteSeg in stereod (forward camera)
2. Deploy YOLOv8n + DepthAnything to leftd/rightd (already working)
3. Implement geometric fusion in groundd/gridd to project forward segmentation to lateral areas

**Medium Term (Next Sprint):**
1. Collect calibration datasets from test drives
2. Convert HITNet to AXCL for improved stereo depth (replaces OpenCV SGBM)
3. Optionally convert PP-LiteSeg to AXCL if lateral segmentation proves necessary

## Files Created
- `/home/vcar/AXCL/models/onnx/hitnet_flyingthings_480x640.onnx` - HITNet ONNX model
- `/home/vcar/AXCL/models/onnx/pp_liteseg_512x512.onnx` - PP-LiteSeg (needs verification)
- `/home/vcar/AXCL/models/config/hitnet_config.json` - Pulsar2 config template
- `/home/vcar/AXCL/models/config/hitnet_simple_config.json` - Simplified config

## Next Steps
1. ✅ Document current status (this file)
2. ⏳ Decide on architecture approach (Options 1-4)
3. ⏳ If Option 2: Collect calibration data
4. ⏳ If Option 3: Download alternative ONNX models
5. ⏳ If Option 4: Implement geometric fusion logic
