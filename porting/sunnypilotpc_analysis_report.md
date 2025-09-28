# OpenPilot RK3588 Migration: Comprehensive Analysis & Implementation Guide

## Overview

The migration to RK3588 devices represents a significant adaptation of OpenPilot (SunnyPilot) to leverage Rockchip's RK3588 SoC with its neural processing unit (NPU) through the RKNN framework. The project demonstrates a complete migration from traditional x86/ARM platforms to specialized embedded hardware.

## Branch Structure & Purpose

| Branch | Purpose | Description |
|--------|---------|-------------|
| `master-rk3588` | RK3588 Hardware Adaptation | UI resolution changes, camera parameter adjustments, hardware-specific optimizations |
| `master-rknn` | Neural Network Migration | RKNN framework integration, model conversion pipeline, NPU acceleration |

## Key Migration Components

### 1. Neural Network Framework Migration (RKNN)

**Core Changes:**
- **Framework Transition**: From TinyGrad/ONNX Runtime → RKNN NPU inference
- **Model Conversion Pipeline**: Complete ONNX to RKNN conversion workflow
- **Quantization Support**: INT8 quantization for improved performance

**RKNN Integration Files:**
```
selfdrive/modeld/rknn/
├── 1check_onnx_types.py           # ONNX model validation
├── 2modify_driving_vision_onnx_input.py  # Input layer modifications
├── 3add_clip_after_mul.py         # Model graph optimizations
├── 4clip_reducesum_output.py      # Output processing
├── 4stabilize_summarizer.py       # Model stabilization
├── 5rknn_model_convert.py         # Main conversion script
├── dataset/                       # Calibration datasets for quantization
├── vision_dataset.txt             # Vision model dataset configuration
└── policy_dataset.txt             # Policy model dataset configuration
```

**Model Conversion Process:**
1. **ONNX Validation**: Check model compatibility and types
2. **Graph Modifications**: Adapt model structure for RKNN constraints
3. **Quantization**: Convert FP32/FP16 models to INT8 using calibration datasets
4. **RKNN Compilation**: Target RK3588 platform with optimization level 3
5. **Runtime Integration**: Replace TinyGrad inference with RKNNLite API

### 2. Hardware Adaptation (RK3588 Platform)

**Display & UI Changes:**
```python
# UI Resolution Adaptation (selfdrive/ui/ui.h)
# Changed from 900.0 to 1095.0 focal length
const Eigen::Matrix3f FCAM_INTRINSIC_MATRIX = (Eigen::Matrix3f() <<
  1095.0, 0.0, 1280.0 / 2,
  0.0, 1095.0, 720.0 / 2,
  0.0, 0.0, 1.0).finished();
```

**Camera Configuration:**
```python
# Camera parameter adjustments (common/transformations/camera.py)
_ar_ox_config = DeviceCameraConfig(CameraConfig(1280, 720, 1095.0), _ar_ox_fisheye, _ar_ox_fisheye)
```

**Environment Variables:**
| Variable | Purpose |
|----------|---------|
| `NO_DM=1` | Disable driver monitoring camera |
| `NO_IMU=1` | Disable IMU when CAN yawRate unavailable |

### 3. Model Integration & Runtime

**RKNN Model Loading:**
```python
# selfdrive/modeld/modeld.py
from rknnlite.api import RKNNLite

VISION_RKNN_PATH = Path(__file__).parent / 'models/driving_vision.rknn'
POLICY_RKNN_PATH = Path(__file__).parent / 'models/driving_policy.rknn'
```

**Dual Model Architecture:**
- **Vision Model**: `driving_vision.rknn` - Road perception and feature extraction
- **Policy Model**: `driving_policy.rknn` - Decision making and control outputs

### 4. Build System & Dependencies

**RKNN Dependencies:**
- `rknn-toolkit2` - Model conversion toolkit
- `rknnlite` - Runtime inference library
- OpenCL support for GPU acceleration

**Build Configuration:**
- Target platform: `rk3588`
- Optimization level: 3 (maximum)
- Quantization: KL divergence algorithm
- Custom string versioning: `v0.0.1`

## Step-by-Step Migration Process

### Phase 1: Environment Setup

1. **Hardware Requirements:**
   - RK3588 development board
   - USB webcams (720p, 78° FOV minimum)
   - Ubuntu 24.04 base system

2. **Software Dependencies:**
   ```bash
   # Install OpenCL support
   sudo apt install pocl-opencl-icd

   # Install RKNN toolkit (vendor-specific)
   pip install rknn-toolkit2
   pip install rknnlite
   ```

3. **Repository Setup:**
   ```bash
   git clone <sunnypilot-repository>
   cd sunnypilot-pc
   git checkout origin/master-rk3588  # or master-rknn for neural network work
   ```

### Phase 2: Model Conversion

1. **Prepare ONNX Models:**
   - Extract original OpenPilot ONNX models
   - Validate model structure and data types

2. **Run Conversion Pipeline:**
   ```bash
   cd selfdrive/modeld/rknn/
   python 1check_onnx_types.py
   python 2modify_driving_vision_onnx_input.py
   python 3add_clip_after_mul.py
   python 4clip_reducesum_output.py
   python 4stabilize_summarizer.py
   python 5rknn_model_convert.py
   ```

3. **Generate Calibration Datasets:**
   - Collect representative input samples
   - Create dataset configuration files
   - Ensure proper quantization coverage

### Phase 3: Hardware Configuration

1. **Camera Calibration:**
   - Use GMLCCalibration or similar tools to get camera intrinsic parameters
   - Extract intrinsic camera matrix
   - Update camera parameters in both files:
     - `common/transformations/camera.py` - line 51: focal length to 1095.0
     - `selfdrive/ui/ui.h` - line 30: FCAM_INTRINSIC_MATRIX focal length to 1095.0

2. **Display Adaptation:**
   - UI resolution adapted to 800x400 for RK3588
   - Modify focal length parameters as shown above
   - Test UI rendering and scaling

3. **Camera Frame Rate Configuration:**
   ```python
   # In tools/webcam/camera.py
   # Set frame rate to multiples of 20 (20, 40, 60 fps recommended)
   ```

### Phase 4: Runtime Integration

1. **Process Configuration:**
   - Disable unnecessary processes for RK3588 in `selfdrive/selfdrived/selfdrived.py`
   - Optimize memory usage
   - Configure real-time scheduling

2. **Model Loading:**
   - Replace TinyGrad model loading with RKNN in `selfdrive/modeld/modeld.py`
   - Implement proper error handling
   - Validate inference outputs

3. **RKNN Runtime Setup:**
   ```python
   # Key changes in modeld.py
   from rknnlite.api import RKNNLite

   # Model paths
   VISION_RKNN_PATH = Path(__file__).parent / 'models/driving_vision.rknn'
   POLICY_RKNN_PATH = Path(__file__).parent / 'models/driving_policy.rknn'
   ```

### Phase 5: Testing & Validation

1. **Functionality Testing:**
   - Verify camera input processing
   - Check model inference performance
   - Validate control outputs

2. **Performance Optimization:**
   - Monitor NPU utilization
   - Optimize memory bandwidth
   - Fine-tune inference frequency

3. **First-Time Setup Notes:**
   - Complete Training Guide on `master-new-pc` branch first
   - Switch to `master-rk3588` branch after initial setup
   - This is only needed on the first run due to UI resolution changes

## Technical Challenges & Solutions

### Challenge 1: Model Compatibility
**Issue**: ONNX models required modifications for RKNN compatibility
**Solution**: Multi-stage conversion pipeline with graph optimizations

### Challenge 2: Quantization Accuracy
**Issue**: INT8 quantization affecting model precision
**Solution**: Comprehensive calibration datasets and KL divergence algorithm

### Challenge 3: Memory Management
**Issue**: Limited memory on embedded platform
**Solution**: Optimized buffer management and reduced precision where possible

### Challenge 4: Real-time Performance
**Issue**: Meeting real-time inference requirements
**Solution**: NPU acceleration and optimized inference pipeline

## Code Analysis: Key Implementation Details

### RKNN Model Conversion Configuration

```python
# selfdrive/modeld/rknn/5rknn_model_convert.py
rknn.config(
    quantized_algorithm='kl_divergence',
    target_platform='rk3588',
    optimization_level=3,
    custom_string='v0.0.1'
)

# Build with quantization
ret = rknn.build(do_quantization=True, dataset=dataset)
```

### Runtime Model Loading

```python
# selfdrive/modeld/modeld.py
class ModelState:
    def __init__(self, context: CLContext):
        # Load metadata for both models
        with open(VISION_METADATA_PATH, 'rb') as f:
            vision_metadata = pickle.load(f)
            self.vision_input_shapes = vision_metadata['input_shapes']
            self.vision_output_slices = vision_metadata['output_slices']

        with open(POLICY_METADATA_PATH, 'rb') as f:
            policy_metadata = pickle.load(f)
            self.policy_input_shapes = policy_metadata['input_shapes']
            self.policy_output_slices = policy_metadata['output_slices']
```

### Camera Parameter Updates

```python
# common/transformations/camera.py (line 51)
_ar_ox_config = DeviceCameraConfig(
    CameraConfig(1280, 720, 1095.0),  # Changed from 900.0 to 1095.0
    _ar_ox_fisheye,
    _ar_ox_fisheye
)
```

```cpp
// selfdrive/ui/ui.h (lines 29-32)
const Eigen::Matrix3f FCAM_INTRINSIC_MATRIX = (Eigen::Matrix3f() <<
  1095.0, 0.0, 1280.0 / 2,  // Changed from 900.0 to 1095.0
  0.0, 1095.0, 720.0 / 2,   // Changed from 900.0 to 1095.0
  0.0, 0.0, 1.0).finished();
```

## Performance Characteristics

**Expected Performance Improvements:**
- **NPU Acceleration**: ~5-10x inference speedup vs CPU
- **Power Efficiency**: Significant reduction in power consumption
- **Memory Usage**: Optimized for embedded constraints (INT8 quantization)
- **Thermal Management**: Better heat dissipation vs high-power alternatives

**RKNN Model Specifications:**
- **Input Format**: INT8 quantized inputs
- **Target Platform**: RK3588 NPU
- **Optimization Level**: 3 (maximum)
- **Quantization Algorithm**: KL divergence

## Deployment Considerations

1. **First-Time Setup Protocol**:
   - Complete Training Guide on `master-new-pc` branch first
   - Switch to `master-rk3588` branch after initial setup
   - This resolves UI resolution compatibility issues

2. **Camera Configuration Requirements**:
   - Calibrate cameras using GMLCCalibration before deployment
   - Set appropriate frame rates (20fps multiples recommended: 20, 40, 60)
   - Verify 78° FOV coverage minimum
   - Update both `camera.py` and `ui.h` with intrinsic parameters

3. **System Resources Management**:
   - Monitor NPU utilization through system tools
   - Ensure adequate cooling for sustained operation
   - Validate real-time constraints (20Hz model inference)

4. **Environment Variables for Optimization**:
   ```bash
   # Disable driver monitoring if not needed (safety responsibility on user)
   export NO_DM=1

   # Disable IMU when CAN yawRate not available
   export NO_IMU=1

   # Run with webcam
   USE_WEBCAM=1 system/manager/manager.py
   ```

## File Structure Changes Summary

### New Files Added (RKNN Branch):
```
selfdrive/modeld/rknn/           # Complete RKNN conversion pipeline
├── conversion scripts (1-5)     # Multi-stage model conversion
├── dataset/                     # Calibration data for quantization
└── configuration files          # Dataset and model configs

selfdrive/modeld/models/
├── driving_vision.rknn          # Converted vision model
└── driving_policy.rknn          # Converted policy model

sunnypilot/modeld_v2/rknn/       # Alternative modeld_v2 RKNN integration
```

### Modified Files:
```
selfdrive/modeld/modeld.py       # RKNN runtime integration
selfdrive/ui/ui.h               # Camera intrinsic matrix updates
common/transformations/camera.py # Camera configuration changes
selfdrive/selfdrived/selfdrived.py # Process optimization
README.md                       # Platform-specific documentation
```

## Future Migration Guidelines

For migrating OpenPilot to other embedded platforms:

1. **Assess NPU/GPU Capabilities**:
   - Determine available acceleration frameworks (TensorRT, OpenVINO, etc.)
   - Evaluate quantization support and precision requirements

2. **Model Conversion Pipeline**:
   - Develop platform-specific conversion scripts
   - Create calibration datasets for quantization
   - Validate model accuracy post-conversion

3. **Hardware Abstraction Layer**:
   - Create hardware-specific configuration modules
   - Abstract camera and sensor interfaces
   - Implement platform-specific optimizations

4. **Performance Validation**:
   - Establish benchmarks for real-time constraints
   - Create automated testing pipelines
   - Monitor resource utilization patterns

5. **Incremental Integration**:
   - Test individual components before system integration
   - Maintain compatibility with existing codebase
   - Document platform-specific requirements

## Conclusion

The RK3588 migration demonstrates a complete adaptation of a complex autonomous driving system to specialized embedded hardware. This migration showcases:

- **Successful NPU Integration**: Complete transition from CPU/GPU inference to dedicated NPU
- **Optimized Performance**: Significant improvements in power efficiency and inference speed
- **Maintainable Architecture**: Clean separation between platform-specific and generic code
- **Comprehensive Documentation**: Clear migration path for future platform adaptations

This implementation serves as a template for migrating OpenPilot to other embedded platforms, demonstrating the flexibility of the OpenPilot architecture and the potential for deploying advanced AI systems on resource-constrained hardware.

The dual-branch approach (`master-rk3588` for hardware adaptation and `master-rknn` for neural network migration) provides a clear separation of concerns and allows for independent development and testing of each component.